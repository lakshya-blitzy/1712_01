"""Process-level parity tests for the Flask port of ``server (1).js``.

Every test here spawns the real entrypoint — ``sys.executable app.py`` from the
repository root, the command the README documents — and asserts the behaviour
that exists only outside the WSGI seam: the single startup line, silence per
request, the headers that reach the socket, HEAD framing, the reply to an
HTTP/1.0 request, an answer on the host's non-loopback address (the only way
to tell a bind on every interface from a loopback-only bind), correctness at
50-way concurrency, exit code 1 with nothing on stdout when the port is taken,
prompt death on ``SIGTERM`` with the port released, and a silent exit-0 finish
on ``SIGINT``.

Two serving-layer answers a client can see are covered as well: a request line
that names no version is served the same 14 bytes in a framed reply, where the
version it is read as would suppress the status line and every header, and an
``Expect: 100-continue`` request receives one interim frame rather than two. A
line the parser itself refuses still gets a framed page, never a bare body.

``app.py`` is never imported: importing is a different seam, and it would also
risk binding the port in-process.

This module serialises on the port instead of assuming it is alone. The port is
the literal ``3000`` the source binds, so only one server can bind it
host-wide: a session-scoped fixture takes this module's own claim on the port,
then waits, bounded, for the port itself to be free, and skips with a reason
naming the port and nothing else when something else keeps it. Two runs of this
module on one host therefore take turns instead of colliding. It must still
not be run under ``pytest -n``/xdist: worker parallelism would put every worker
behind this same claim in turn, so the module's cases still run one at a time,
and the workers that do not get the claim wait for it or skip it rather than
testing anything.

Every expectation is a hand-written literal rather than an import of the
application's constants, so a change to ``app.py`` cannot silently rewrite what
is asserted. The module reads no environment variable and passes no ``env=`` to
its children, so the service is observed exactly as an operator starts it.
"""

import contextlib
import os
import queue
import signal
import socket
import stat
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

# The readiness line the source logs, including its newline and its trailing
# slash; the text is the contract, not a prefix of it.
STARTUP_LINE = b"Server running at http://127.0.0.1:3000/\n"
EXPECTED_BODY = b"Hello, World!\n"
EXPECTED_LENGTH = b"14"

# Request lines the serving layer's parser reads as HTTP/0.9: the version the
# stdlib assumes for a line that names none, and the version such a line can
# name outright. That version suppresses the status line and every header, so
# the reply is framed by the serving layer's own version; the original answered
# every one of these lines with the 14 bytes, for every method it carried.
HTTP_0_9_REQUEST_LINES = (
    b"GET /\r\n\r\n",
    b"GET / HTTP/0.9\r\n\r\n",
    b"GET /\r\nHost: h\r\n\r\n",
    b"POST /\r\n\r\n",
    b"DELETE /\r\n\r\n",
    b"POST /foo\r\n\r\n",
    b"OPTIONS *\r\n\r\n",
    b"POST /\r\nContent-Length: 3\r\n\r\nabc",
    # The original refused this shape, whose two tokens leave the target
    # empty; this side answers it, parser-layer acceptance being the accepted
    # difference, and only a refusal of something the original served would
    # break the contract.
    b"GET  HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n",
)

# Request lines the serving layer's own parser still refuses, as the original
# did: one token cannot be a request line, and a version token that is not
# ``HTTP/<digits>.<digits>`` is rejected. Each is answered with the serving
# layer's framed page, never a bare body.
REFUSED_REQUEST_LINES = (
    b"GARBAGE\r\n\r\n",
    b"GET / HTTP/1x\r\n\r\n",
)

# A body-carrying request that asks to be told when to send it. Node wrote one
# interim frame; the serving layer writes its own, so the stdlib handler's
# second one must not reach the wire.
EXPECT_CONTINUE_REQUEST = (
    b"POST / HTTP/1.1\r\n"
    b"Host: 127.0.0.1:3000\r\n"
    b"Content-Length: 5\r\n"
    b"Expect: 100-continue\r\n"
    b"\r\n"
    b"hello"
)
EXPECT_CONTINUE_FRAME = b"HTTP/1.1 100 Continue\r\n\r\n"

STARTUP_TIMEOUT = 15.0
SOCKET_TIMEOUT = 10.0

# Only one process host-wide can bind the literal port, so a run claims
# the port for the whole session and waits this long for the port itself
# to be free before it skips. The claim is an advisory lock on a file
# inside a directory this user created for itself: a name in a directory
# other users can write to belongs to whoever creates it first, and a
# process there could hold the claim and skip every assertion below, or
# hand this module a FIFO instead of a file and fail the whole module.
PORT_FREE_TIMEOUT = 60.0
PORT_FREE_POLL = 0.25
CLAIM_DIRECTORY_NAME = "parity-port3000-claim"
CLAIM_FILE_NAME = "port.lock"

# HEAD declares no length, so its reply is bounded by the serving layer closing
# the socket: one brief read is enough to show whether a body followed.
HEAD_BODY_GRACE = 1.0


def _terminate(proc, timeout=10.0):
    """End a child, waiting for it and escalating only if it ignores
    SIGTERM."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=timeout)


def _fail_startup(proc, reason):
    """Report a child that never printed its startup line, with its stderr.

    The message carries only what this run observed: the caller's ``reason``
    and the child's own stderr. Every caller gets here after this module
    claimed the port and its wildcard probe confirmed nothing holds it, so a
    port conflict is named only when the child's stderr shows the bind failing
    that way; otherwise the reader is sent to the child's own output instead of
    to a cause this module has just ruled out.
    """
    _terminate(proc)
    stderr = proc.stderr.read().decode("utf-8", "replace")
    lowered = stderr.lower()
    bind_conflict_markers = (
        "address already in use",
        "in use by another program",
        "eaddrinuse",
    )
    message = f"app.py did not report readiness: {reason}.\n"
    if any(marker in lowered for marker in bind_conflict_markers):
        message += (
            f"Port {PORT} is the likely cause: the child's stderr "
            "reports the address is already in use.\n"
        )
    if stderr.strip():
        message += f"child stderr:\n{stderr}"
    else:
        message += "child stderr: the child wrote nothing to it"
    pytest.fail(message)


def _read_startup(proc):
    """Return the child's first stdout line, bounded by ``STARTUP_TIMEOUT``.

    A hung child fails the test instead of hanging the suite, and a child that
    died first is reported with the serving layer's own diagnostic. The line is
    collected on its own thread because pipe readiness cannot be polled on all
    platforms and a bare ``readline`` would block past the deadline on a
    partial line; the deadline therefore bounds the wait, never the read. That
    thread takes exactly one line and exits, so everything written after it
    stays in the child's buffered stdout for ``_stop`` to observe.
    """
    lines = queue.Queue(maxsize=1)

    def read_one_line():
        try:
            lines.put(proc.stdout.readline())
        except (OSError, ValueError):
            # The pipe went away under the read: report it as a closed stdout.
            lines.put(b"")

    threading.Thread(target=read_one_line, daemon=True).start()
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _fail_startup(proc, f"no startup line within {STARTUP_TIMEOUT}s")
        try:
            line = lines.get(timeout=min(remaining, 0.5))
        except queue.Empty:
            if proc.poll() is not None:
                _fail_startup(
                    proc,
                    f"exited with status {proc.returncode} "
                    "before printing a line",
                )
            continue
        if not line:
            reason = "closed stdout before printing a line"
            status = proc.poll()
            if status is not None:
                reason = f"exited with status {status} before printing a line"
            _fail_startup(proc, reason)
        return line


def _port_is_free():
    """Report whether nothing on this host holds the literal port.

    ``SO_REUSEADDR`` lets the probe bind past a ``TIME_WAIT`` socket an earlier
    server left behind while still failing against a live listener, and a bind
    on the wildcard address also collides with a listener bound to one address
    only. The socket is closed on every path, so the probe holds nothing.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is None:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        else:
            # Windows sees a live listener only through an exclusive bind.
            probe.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        probe.bind(("0.0.0.0", PORT))
    except OSError:
        return False
    finally:
        probe.close()
    return True


def _await_free_port(deadline):
    """Wait until the port is free, skipping once ``deadline`` has passed.

    The claim below excludes another run of this module; the probe answers for
    a server started some other way, whose owner takes no lock. It holds no
    socket, so the bind-conflict test's deliberate second instance still
    collides with the application's own listener: this wait can neither fake
    nor mask that conflict.
    """
    while not _port_is_free():
        if time.monotonic() >= deadline:
            pytest.skip(
                f"port {PORT} is held by another process on this host; this "
                "module cannot spawn its server"
            )
        time.sleep(PORT_FREE_POLL)


def _user_id():
    """Return this process's numeric user id, or ``0`` where it has none."""
    getter = getattr(os, "getuid", None)
    return 0 if getter is None else getter()


def _claim_path():
    """Return the claim file's path, creating this user's directory for it.

    The directory is created with no permission for anybody else, so a
    file inside it cannot be put there by another user, and both the
    directory and the file stay in place between runs: unlinking a file a
    waiting run holds would hand the next run a different file at the same
    path. ``None`` means this run has no claim, and the port probe alone
    then decides whether the suite may run.
    """
    directory = Path("/tmp") / f"{CLAIM_DIRECTORY_NAME}-{_user_id()}"
    try:
        os.mkdir(directory, 0o700)
    except FileExistsError:
        pass
    except OSError:
        return None
    try:
        info = os.lstat(directory)
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        return None
    if info.st_uid != _user_id() or info.st_mode & 0o077:
        return None
    return directory / CLAIM_FILE_NAME


def _open_claim(path):
    """Open the claim as one plain file of this user's, or return ``None``.

    ``O_NOFOLLOW`` refuses a symlink and ``O_NONBLOCK`` keeps the open from
    waiting on a FIFO; the descriptor is kept only when it is a regular
    file this user owns. Anything else is closed and treated as no claim,
    so a surprising object at that path costs this run its exclusion rather
    than hanging the suite or skipping its assertions.
    """
    flags = os.O_CREAT | os.O_RDWR | os.O_CLOEXEC
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path, flags, 0o600)
    except OSError:
        return None
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != _user_id():
        os.close(descriptor)
        return None
    return descriptor


@contextlib.contextmanager
def _port_claim(deadline):
    """Hold this run's advisory claim on the port, or go on without one.

    A probe cannot be atomic with a child's bind, so two runs would still
    race between the probe and the bind: the claim is what makes the port
    exclusive, and what lets two runs of this module take turns instead of
    colliding. A claim this run cannot take costs only that exclusion — the
    platform has no advisory file locks, the claim file cannot be opened as
    one plain file of this user's, or another process keeps holding it past
    ``deadline``. The port probe that follows then answers for the port
    itself and skips naming the port alone, so nothing at the claim's path
    can turn the assertions below into a skip.
    """
    try:
        import fcntl
    except ImportError:
        # Windows has no advisory file locks; the probe still applies there.
        yield
        return
    path = _claim_path()
    descriptor = None if path is None else _open_claim(path)
    if descriptor is None:
        yield
        return
    try:
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    # The claim is not this run's to take: the port probe
                    # is the remaining arbitration, so go on to it.
                    break
                time.sleep(PORT_FREE_POLL)
                continue
            break
        yield
    finally:
        os.close(descriptor)


@pytest.fixture(scope="session", autouse=True)
def exclusive_port():
    """Hold the port for this session, once it is this run's to bind."""
    with _port_claim(time.monotonic() + PORT_FREE_TIMEOUT):
        _await_free_port(time.monotonic() + PORT_FREE_TIMEOUT)
        yield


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
    consumed, which is how "nothing per request" is asserted once the child has
    exited rather than by polling a live pipe.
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
                f"connection closed with {remaining} of {count} body bytes "
                "outstanding"
            )
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_header_block(sock):
    """Read until the blank line ends the header block, returning all of it.

    The buffer may carry body bytes read in the same ``recv``; the caller
    counts them against the declared length rather than discarding and
    re-reading them.
    """
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buffer += chunk
    return buffer


def _non_loopback_ipv4():
    """Return this host's non-loopback IPv4 address, or ``None``.

    The UDP connect sends no packet: it only asks the routing table which local
    address would carry one, and that is the address another host reaches this
    service on. The hostname lookup is the fallback for a host with no default
    route, and an address counts only when it is neither loopback nor the
    wildcard.
    """
    addresses = []
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        addresses.append(probe.getsockname()[0])
    except OSError:
        # No route out: the hostname lookup below is the remaining source.
        pass
    finally:
        probe.close()
    try:
        addresses.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        # An unresolvable hostname leaves whatever the route table reported.
        pass
    for address in addresses:
        if address and not address.startswith("127.") and address != "0.0.0.0":
            return address
    return None


def _request(raw_request, host=HOST):
    """Send raw request bytes and return the reply framed by its own headers.

    Framing comes from ``Content-Length`` and never from reading to EOF: this
    serving layer drains the request socket after replying, so a client that
    waits for EOF can hang until its own timeout. A reply that declares no
    length is bounded by the serving layer closing the socket — for HEAD one
    brief read must come back empty, so a reply that stays open past
    ``HEAD_BODY_GRACE``, or a body arriving after it, fails here instead of
    scoring as a body-less reply. ``host`` is the address dialled: the loopback
    unless a test needs to prove the bind covers every interface.
    """
    method = raw_request.split(b" ", 1)[0]
    with socket.create_connection(
        (host, PORT), timeout=SOCKET_TIMEOUT
    ) as sock:
        sock.sendall(raw_request)
        received = _read_header_block(sock)
        head, _, body = received.partition(b"\r\n\r\n")
        head += b"\r\n\r\n"
        _, headers, _ = _split_response(head)
        lengths = _header(headers, b"content-length")

        if method == b"HEAD":
            sock.settimeout(HEAD_BODY_GRACE)
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                pytest.fail(
                    "HEAD reply was neither closed nor ended within "
                    f"HEAD_BODY_GRACE ({HEAD_BODY_GRACE}s): a body-less "
                    "reply cannot be told from a stalled connection"
                )
            if chunk:
                pytest.fail(
                    f"HEAD reply carried {len(chunk)} body bytes: {chunk!r}"
                )
            # The empty chunk is itself the observation: the serving layer
            # closed the reply, which is what ends a reply that declares no
            # body on a connection it will not reuse.
        elif lengths:
            outstanding = int(lengths[0]) - len(body)
            if outstanding > 0:
                body += _recv_exactly(sock, outstanding)

        return head + body


def test_startup_line_is_exact_and_the_only_output():
    """The startup line is the readiness contract, and nothing follows it."""
    with running_server() as (proc, startup):
        assert startup == STARTUP_LINE, (
            "startup line differs from the readiness line the source logs: "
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

    # The original logs once, at startup, and never per request: that is why
    # the application silences the access log and keeps the serving layer
    # quiet.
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
    assert _header(headers, b"keep-alive") == []
    assert body == EXPECTED_BODY
    assert len(body) == 14


def test_a_request_past_the_stdlib_header_cap_is_still_served():
    """A request with more headers than the stdlib allows is still answered.

    The stdlib's request parser refuses a request carrying 100 headers with
    "431 Too many headers" before any application code runs. The original's
    Node 22 parser served up to 1000 header lines and refused the 1001st with
    the same 431, so the raised ceiling admits every count it served; a
    refusal past it is the serving layer's own page, not an answer the
    application codes. This request, well past the default, still gets the one
    reply: status 200 and the 14 bytes.
    """
    request = b"GET / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n"
    request += b"".join(
        b"X-H" + str(index).encode("ascii") + b": 1\r\n"
        for index in range(150)
    )
    request += b"\r\n"
    with running_server():
        reply = _request(request)
        status_line, headers, body = _split_response(reply)

    assert status_line == b"HTTP/1.1 200 OK"
    assert _header(headers, b"content-length") == [EXPECTED_LENGTH]
    assert body == EXPECTED_BODY
    assert len(body) == 14


def test_non_loopback_address_gets_the_same_reply():
    """The bind covers every interface, so another host can reach it.

    Every other request here dials the loopback address, which a server bound
    to ``127.0.0.1`` answers just as well. Dialling the address this host
    itself is reached on is the only way to tell a bind on every interface from
    a loopback-only bind, so this one request proves it and the rest stay on
    the loopback the startup line names.
    """
    address = _non_loopback_ipv4()
    if address is None:
        pytest.skip("this host has no non-loopback IPv4 address to dial")
    request = b"GET / HTTP/1.1\r\nHost: " + address.encode("ascii")
    request += b":3000\r\n\r\n"
    with running_server():
        reply = _request(request, host=address)
        status_line, headers, body = _split_response(reply)

    assert status_line == b"HTTP/1.1 200 OK"
    assert _header(headers, b"content-length") == [EXPECTED_LENGTH]
    assert body == EXPECTED_BODY
    assert len(body) == 14


def test_head_has_no_content_length_and_no_body():
    """HEAD returns the headers only: no length, no body, no media type."""
    with running_server():
        reply = _request(b"HEAD / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n")
        status_line, headers, body = _split_response(reply)

    assert status_line.startswith(b"HTTP/1.1 200")
    # Every reply carries exactly one date, so the absences below are asserted
    # against a header block this test actually parsed, not an empty one.
    assert len(_header(headers, b"date")) == 1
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

    # The serving layer answers with its own protocol version: a request sent
    # as HTTP/1.0 receives a full HTTP/1.1 status line, never its own token
    # echoed back, so the whole line is asserted, not the numeric code alone.
    assert status_line == b"HTTP/1.1 200 OK"
    assert _header(headers, b"content-length") == [EXPECTED_LENGTH]
    assert _header(headers, b"connection") == [b"close"]
    assert _header(headers, b"transfer-encoding") == []
    assert body == EXPECTED_BODY


@pytest.mark.parametrize("raw_request", HTTP_0_9_REQUEST_LINES)
def test_a_request_without_a_version_is_served_the_contract_reply(raw_request):
    """A line the parser reads as HTTP/0.9 gets the framed 200 and 14 bytes.

    That version suppresses the status line and every header when a reply is
    written for it, so the answer is framed by the serving layer's own version
    instead: a bare body would be indistinguishable from a protocol error, and
    the original's client saw the same framed reply for these lines.
    """
    with running_server() as (proc, _startup):
        reply = _request(raw_request)
        remaining_stdout, stderr = _stop(proc)

    status_line, headers, body = _split_response(reply)
    # The whole status line, not the code alone: a reply written for HTTP/0.9
    # carries no status line at all, which this equality rules out.
    assert status_line == b"HTTP/1.1 200 OK", (
        f"{raw_request!r} was answered with {reply!r}"
    )
    assert len(_header(headers, b"date")) == 1
    assert _header(headers, b"content-length") == [EXPECTED_LENGTH]
    assert _header(headers, b"connection") == [b"close"]
    assert _header(headers, b"content-type") == []
    assert _header(headers, b"server") == []
    assert body == EXPECTED_BODY
    assert len(body) == 14
    assert remaining_stdout == b""
    assert stderr == b""


def test_a_head_without_a_version_is_framed_without_a_length_or_a_body():
    """A version-less HEAD is served the reply HEAD always gets: no body.

    HEAD framing survives the version the line is read as: the reply carries no
    length and no chunked alternative, so the socket close is what ends it, and
    no body byte follows the header block.
    """
    with running_server() as (proc, _startup):
        reply = _request(b"HEAD /\r\n\r\n")
        remaining_stdout, stderr = _stop(proc)

    status_line, headers, body = _split_response(reply)
    assert status_line == b"HTTP/1.1 200 OK", reply
    assert len(_header(headers, b"date")) == 1
    assert _header(headers, b"connection") == [b"close"]
    assert _header(headers, b"content-length") == []
    assert _header(headers, b"transfer-encoding") == []
    assert _header(headers, b"content-type") == []
    assert body == b""
    assert remaining_stdout == b""
    assert stderr == b""


@pytest.mark.parametrize("raw_request", REFUSED_REQUEST_LINES)
def test_a_request_the_parser_refuses_gets_a_framed_page(raw_request):
    """A line the parser refuses gets its page, framed, never a bare body."""
    with running_server() as (proc, _startup):
        reply = _request(raw_request)
        remaining_stdout, stderr = _stop(proc)

    status_line, headers, body = _split_response(reply)
    # A bare body carries no status line at all, which is what a reply written
    # for HTTP/0.9 does to every header: the page is the only parseable answer.
    assert status_line.startswith(b"HTTP/1.1 400"), (
        f"{raw_request!r} was answered with {reply!r}"
    )
    assert _header(headers, b"content-length") != [], reply
    assert body != EXPECTED_BODY
    assert remaining_stdout == b""
    assert stderr == b""


def test_expect_100_continue_gets_one_interim_frame():
    """One 100 Continue frame precedes the 200, the way Node wrote it."""
    with running_server() as (proc, _startup):
        with socket.create_connection(
            (HOST, PORT), timeout=SOCKET_TIMEOUT
        ) as sock:
            sock.sendall(EXPECT_CONTINUE_REQUEST)
            buffer = b""
            deadline = time.monotonic() + SOCKET_TIMEOUT
            # Bounded by the socket timeout and this deadline, never by EOF:
            # the serving layer drains the request socket after replying.
            while not buffer.endswith(EXPECTED_BODY):
                if time.monotonic() > deadline:
                    pytest.fail(f"reply never completed: {buffer!r}")
                try:
                    chunk = sock.recv(4096)
                except OSError as exc:
                    pytest.fail(f"no reply within {SOCKET_TIMEOUT}s: {exc!r}")
                if not chunk:
                    pytest.fail(f"connection closed early: {buffer!r}")
                buffer += chunk
        remaining_stdout, stderr = _stop(proc)

    assert buffer.count(EXPECT_CONTINUE_FRAME) == 1, buffer
    assert buffer.count(b"HTTP/1.1 200 OK") == 1, buffer
    assert buffer.endswith(EXPECTED_BODY)
    assert remaining_stdout == b""
    assert stderr == b""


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
            # BaseException, not Exception: a failed framed read raises
            # pytest's Failed (a BaseException), and losing it in the thread
            # would leave a short result list instead of the reason.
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

    # make_server raises before the print runs, so a failed bind stays silent
    # on stdout. The serving layer's wording is its own and is not asserted.
    assert result.returncode == 1
    assert result.stdout == b""
    assert result.stderr != b""


def test_sigint_exits_zero_with_no_output():
    """SIGINT ends the run with status 0 and nothing on either stream.

    The original died by the signal itself, so the port's clean exit is an
    accepted difference; this pins it. The signal is sent only after the
    startup line has been consumed, because one that arrives earlier can land
    before the entrypoint has installed its handler and then produce the
    traceback and signal death the contract rules out.
    """
    if sys.platform == "win32":
        # Popen.send_signal supports only SIGTERM, CTRL_C_EVENT and
        # CTRL_BREAK_EVENT there, and raises ValueError for SIGINT.
        pytest.skip("send_signal cannot deliver SIGINT on Windows")
    with running_server() as (proc, _startup):
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=10)
        remaining_stdout, stderr = _stop(proc)

    # Exit code 0 rather than death by the signal, and no shutdown line: the
    # entrypoint answers an interrupt by ending silently.
    assert proc.returncode == 0
    assert remaining_stdout == b""
    assert stderr == b""


def test_sigterm_ends_the_process_and_releases_the_port():
    """SIGTERM kills the process promptly, silently, and frees the port."""
    with running_server() as (proc, _startup):
        proc.terminate()
        proc.wait(timeout=10)
        # terminate() reports an exit status rather than a signal number on
        # Windows, so the signal number is asserted only where the platform
        # reports one.
        if sys.platform != "win32":
            assert proc.returncode == -signal.SIGTERM
        else:
            assert proc.returncode != 0
        # No shutdown line: the application installs no handler for SIGTERM.
        assert proc.stdout.read() == b""

    # Port released, shown the way an operator would show it: a fresh instance
    # starts and answers.
    with running_server() as (_fresh, startup):
        assert startup == STARTUP_LINE
        reply = _request(b"GET / HTTP/1.1\r\nHost: 127.0.0.1:3000\r\n\r\n")
        status_line, _, body = _split_response(reply)
        assert status_line.startswith(b"HTTP/1.1 200")
        assert body == EXPECTED_BODY
