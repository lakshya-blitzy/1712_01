"""Process-level parity tests for the Flask port of ``server (1).js``.

Every test here spawns the real entrypoint — ``sys.executable app.py`` from the
repository root, the command the README documents — and asserts the behaviour
that exists only outside the WSGI seam: the single startup line, silence per
request, the headers that reach the socket, HEAD framing, the reply to an
HTTP/1.0 request, correctness at 50-way concurrency, exit code 1 with nothing on
stdout when the port is taken, and prompt death on ``SIGTERM`` with the port
released.

``app.py`` is never imported: importing is a different seam, and it would also
risk binding the port in-process.

This module is serial by construction. The port is the literal ``3000`` from
``server (1).js:5``, so only one server can run at a time and the module must not
be run under ``pytest -n``/xdist: parallel workers would each try to bind that
same literal port.

Every expectation is a hand-written literal rather than an import of the
application's constants, so a change to ``app.py`` cannot silently rewrite what
is asserted. The module reads no environment variable and passes no ``env=`` to
its children, so the service is observed exactly as an operator starts it.
"""

import contextlib
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = REPO_ROOT / "app.py"

HOST = "127.0.0.1"
PORT = 3000

# The readiness line of server (1).js:5, including its newline and its trailing
# slash; the text is the contract, not a prefix of it.
STARTUP_LINE = b"Server running at http://127.0.0.1:3000/\n"
EXPECTED_BODY = b"Hello, World!\n"
EXPECTED_LENGTH = b"14"

STARTUP_TIMEOUT = 15.0
SOCKET_TIMEOUT = 10.0

# HEAD declares no length, so its reply is bounded by the serving layer closing
# the socket: one brief read is enough to show whether a body followed.
HEAD_BODY_GRACE = 1.0


def _terminate(proc, timeout=10.0):
    """End a child, waiting for it and escalating only if it ignores SIGTERM."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=timeout)


def _fail_startup(proc, reason):
    """Report a child that never printed its startup line, with its stderr."""
    _terminate(proc)
    stderr = proc.stderr.read().decode("utf-8", "replace")
    pytest.fail(
        f"app.py did not report readiness: {reason}.\n"
        f"Port {PORT} is most likely already in use by another process.\n"
        f"child stderr:\n{stderr}"
    )


def _read_startup(proc):
    """Return the child's first stdout line, bounded by ``STARTUP_TIMEOUT``.

    A hung child fails the test instead of hanging the suite, and a child that
    died first is reported with the serving layer's own diagnostic.
    """
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _fail_startup(proc, f"no startup line within {STARTUP_TIMEOUT}s")
        ready, _, _ = select.select([proc.stdout], [], [], min(remaining, 0.5))
        if not ready:
            if proc.poll() is not None:
                _fail_startup(
                    proc,
                    f"exited with status {proc.returncode} before printing a line",
                )
            continue
        line = proc.stdout.readline()
        if not line:
            _fail_startup(proc, "closed stdout before printing a line")
        return line


@contextlib.contextmanager
def running_server():
    """Run the real entrypoint and yield ``(process, startup_line)``.

    The single startup line is consumed before yielding, so the caller observes
    a server that is already listening and any later stdout is exactly the
    per-request output the original never produced. Teardown always runs: a
    leaked child would keep port 3000 bound and fail every later test here.
    """
    proc = subprocess.Popen(
        [sys.executable, str(APP_PATH)],
        cwd=str(REPO_ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        startup = _read_startup(proc)
        yield proc, startup
    finally:
        _terminate(proc)
        proc.stdout.close()
        proc.stderr.close()


def _stop(proc):
    """End a child and return ``(remaining_stdout, remaining_stderr)``.

    What comes back is everything written after the startup line already
    consumed, which is how "nothing per request" is asserted without racing a
    ``select`` against a live pipe.
    """
    _terminate(proc)
    return proc.stdout.read(), proc.stderr.read()


def _split_response(raw):
    """Split a reply into ``(status_line, headers, body)``.

    Header names are lowercased so lookups are case-insensitive; repeated
    headers are kept as separate entries, so "absent" and "present once" are
    both expressible.
    """
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    status_line = lines[0]
    headers = []
    for line in lines[1:]:
        if not line:
            continue
        name, _, value = line.partition(b":")
        headers.append((name.strip().lower(), value.strip()))
    return status_line, headers, body


def _header(headers, name):
    """Return every value recorded for a lowercased header name."""
    return [value for header_name, value in headers if header_name == name]


def _recv_exactly(sock, count):
    """Read exactly ``count`` bytes or fail, never reading past them."""
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(min(remaining, 65536))
        if not chunk:
            pytest.fail(
                f"connection closed with {remaining} of {count} body bytes outstanding"
            )
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_header_block(sock):
    """Read until the blank line ends the header block, returning all of it.

    The buffer may carry body bytes read in the same ``recv``; the caller counts
    them against the declared length rather than discarding and re-reading them.
    """
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buffer += chunk
    return buffer


def _request(raw_request):
    """Send raw request bytes and return the reply framed by its own headers.

    Framing comes from ``Content-Length`` and never from reading to EOF: this
    serving layer drains the request socket after replying, so a client that
    waits for EOF can hang until its own timeout. A reply that declares no
    length is bounded by the serving layer closing the socket — for HEAD one
    brief read proves whether a body followed.
    """
    method = raw_request.split(b" ", 1)[0]
    with socket.create_connection((HOST, PORT), timeout=SOCKET_TIMEOUT) as sock:
        sock.sendall(raw_request)
        received = _read_header_block(sock)
        head, _, body = received.partition(b"\r\n\r\n")
        head += b"\r\n\r\n"
        _, headers, _ = _split_response(head)
        lengths = _header(headers, b"content-length")

        if method == b"HEAD":
            sock.settimeout(HEAD_BODY_GRACE)
            try:
                body += sock.recv(4096)
            except OSError:
                # The serving layer ended the reply without sending a body.
                pass
        elif lengths:
            outstanding = int(lengths[0]) - len(body)
            if outstanding > 0:
                body += _recv_exactly(sock, outstanding)

        return head + body


def test_startup_line_is_exact_and_the_only_output():
    """The startup line is the readiness contract, and nothing follows it."""
    with running_server() as (proc, startup):
        assert startup == STARTUP_LINE, (
            "startup line differs from server (1).js:5: "
            f"expected {STARTUP_LINE!r}, got {startup!r}"
        )
        for _ in range(5):
            reply = _request(
                b"GET / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n"
            )
            status_line, _, body = _split_response(reply)
            assert status_line.startswith(b"HTTP/1.1 200")
            assert body == EXPECTED_BODY
        remaining_stdout, stderr = _stop(proc)

    # The original logs once, at startup, and never per request: that is why the
    # application silences the access log and keeps the serving layer quiet.
    assert remaining_stdout == b""
    assert stderr == b""


def test_get_response_headers_on_the_wire():
    """A GET carries the framing headers and none of the absent ones."""
    with running_server():
        reply = _request(b"GET / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n")
        status_line, headers, body = _split_response(reply)

    assert status_line.startswith(b"HTTP/1.1 200")
    # A date is required on every reply; its value is never asserted.
    assert len(_header(headers, b"date")) == 1
    assert _header(headers, b"content-length") == [EXPECTED_LENGTH]
    assert _header(headers, b"content-type") == []
    assert _header(headers, b"server") == []
    assert _header(headers, b"transfer-encoding") == []
    # The serving layer closes every connection and appends this itself; the
    # application therefore emits no keep-alive header, so a single truthful
    # value reaches the client instead of a contradictory pair.
    assert _header(headers, b"connection") == [b"close"]
    assert body == EXPECTED_BODY
    assert len(body) == 14


def test_head_has_no_content_length_and_no_body():
    """HEAD returns the headers only: no length, no body, no media type."""
    with running_server():
        reply = _request(b"HEAD / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n")
        status_line, headers, body = _split_response(reply)

    assert status_line.startswith(b"HTTP/1.1 200")
    assert _header(headers, b"content-length") == []
    assert _header(headers, b"transfer-encoding") == []
    assert _header(headers, b"content-type") == []
    assert _header(headers, b"server") == []
    assert body == b""


def test_http_1_0_request_is_length_delimited_and_closes():
    """An HTTP/1.0 request needs no Host and is delimited by a length."""
    with running_server():
        reply = _request(b"GET / HTTP/1.0\r\n\r\n")
        status_line, headers, body = _split_response(reply)

    # The serving layer answers with its own protocol version, so only the code
    # is asserted here, never the request's token echoed back.
    assert status_line.split(b" ", 2)[1] == b"200"
    assert _header(headers, b"content-length") == [EXPECTED_LENGTH]
    assert _header(headers, b"connection") == [b"close"]
    assert _header(headers, b"transfer-encoding") == []
    assert body == EXPECTED_BODY


def test_200_requests_at_50_way_concurrency_are_all_identical():
    """Concurrency never changes the reply: 200 of 200 are the same answer."""
    results = []
    errors = []
    lock = threading.Lock()

    def worker(index):
        try:
            reply = _request(
                b"GET /batch/"
                + str(index).encode("ascii")
                + b" HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n"
            )
            status_line, _, body = _split_response(reply)
            record = (status_line, body)
        except BaseException as exc:
            # BaseException, not Exception: a failed framed read raises pytest's
            # Failed (a BaseException), and losing it in the thread would leave a
            # short result list instead of the reason.
            with lock:
                errors.append(f"request {index}: {exc!r}")
            return
        with lock:
            results.append(record)

    with running_server() as (proc, _startup):
        for batch in range(4):
            threads = [
                threading.Thread(target=worker, args=(batch * 50 + offset,))
                for offset in range(50)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=60)
            stranded = [thread.name for thread in threads if thread.is_alive()]
            assert stranded == [], f"requests did not finish: {stranded}"
        remaining_stdout, stderr = _stop(proc)

    assert remaining_stdout == b""
    assert stderr == b""
    assert errors == []
    assert len(results) == 200
    assert set(results) == {(b"HTTP/1.1 200 OK", EXPECTED_BODY)}


def test_bind_conflict_exits_1_with_no_stdout():
    """A busy port fails the bind before the startup line is printed."""
    with running_server():
        result = subprocess.run(
            [sys.executable, str(APP_PATH)],
            cwd=str(REPO_ROOT),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            check=False,
        )

    # make_server raises before the print runs, so a failed bind stays silent on
    # stdout. The serving layer's wording is its own and is not asserted.
    assert result.returncode == 1
    assert result.stdout == b""
    assert result.stderr != b""


def test_sigterm_ends_the_process_and_releases_the_port():
    """SIGTERM kills the process promptly, silently, and frees the port."""
    with running_server() as (proc, _startup):
        proc.terminate()
        proc.wait(timeout=10)
        if sys.platform != "win32":
            assert proc.returncode == -signal.SIGTERM
        else:
            assert proc.returncode != 0
        # No shutdown line: the application installs no signal handler.
        assert proc.stdout.read() == b""

    # Port released, shown the way an operator would show it: a fresh instance
    # starts and answers.
    with running_server() as (_fresh, startup):
        assert startup == STARTUP_LINE
        reply = _request(b"GET / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n")
        status_line, _, body = _split_response(reply)
        assert status_line.startswith(b"HTTP/1.1 200")
        assert body == EXPECTED_BODY

