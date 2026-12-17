"""In-process assertions on the contract the ported responder must preserve.

Every request here is answered by ``app.py``'s WSGI callable through Flask's
test client, so no socket is opened and port 3000 is never bound: this module
passes while another process holds the port. The expected values are literals
written out in this file rather than imported from the application, so a change
to ``app.py`` cannot silently rewrite the expectation it is checked against.
Headers produced by the serving layer rather than by the application —
``Date``, ``Server`` and ``Connection: close`` — never appear in an
in-process response and are asserted in ``tests/test_process.py`` instead. The
one assertion about the serving layer itself reads the handler class the
entrypoint installs, so it opens no socket either.
"""

import sys
from pathlib import Path

import pytest

# ``pytest tests/test_parity.py`` puts ``tests/`` on ``sys.path``, not the
# repository root, so the root is prepended before the application is imported.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import ParityRequestHandler, app as flask_app  # noqa: E402

# The whole response of ``server (1).js``: ``res.end('Hello, World!\n')``.
EXPECTED_BODY = b"Hello, World!\n"
EXPECTED_LENGTH = "14"
# The only header a non-HEAD answer carries in process; ``Date``, ``Server``
# and ``Connection`` come from the serving layer and are asserted on the wire.
EXPECTED_HEADERS = (("content-length", EXPECTED_LENGTH),)

# Node's headersTimeout (60 seconds) destroyed a connection that had not
# finished sending its headers; without a bound the port would hold a serving
# thread for ever on a silent socket. The expiry costs a minute to watch on the
# wire, so the bound is asserted where the handler declares it.
EXPECTED_IDLE_TIMEOUT = 60

# Every method the Node listener answered, including the two a route table
# would refuse or handle itself.
NON_HEAD_METHODS = (
    "GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "TRACE"
)
PATHS = ("/", "/admin/nested?x=1", "/.env")
HEAD_METHOD = "HEAD"


def header_snapshot(response):
    """Return the response's headers as a comparable, case-normalised tuple.

    Status and body alone are not the identity of a response: a branch that
    varied only the header set — an extra header, a different
    ``Content-Length``, ``Allow`` or ``Vary`` — would answer with the same code
    and the same bytes.
    """
    return tuple(
        sorted(
            (name.lower(), value) for name, value in response.headers.items()
        )
    )


@pytest.fixture()
def client():
    """A fresh in-process client per test; nothing it does reaches a socket."""
    return flask_app.test_client()


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", NON_HEAD_METHODS)
def test_every_non_head_method_and_path_is_answered_identically(
    client, method, path
):
    response = client.open(path, method=method)

    assert response.status_code == 200
    assert response.data == EXPECTED_BODY
    # Asserted separately from the bytes so a length regression names itself.
    assert len(response.data) == 14
    assert response.headers["Content-Length"] == EXPECTED_LENGTH

    # The listener set no header, so the Node runtime derived none of these and
    # the port must not emit them either.
    assert "Content-Type" not in response.headers
    assert "Transfer-Encoding" not in response.headers
    # ``Server`` is written by the serving layer's
    # ``WSGIRequestHandler.send_response``, which the test client never runs,
    # so this line cannot fail here; it is proven on the wire in
    # ``tests/test_process.py::test_get_response_headers_on_the_wire``.
    assert "Server" not in response.headers

    # Connection headers belong to the serving layer: it appends its own
    # ``Connection: close``, so anything the application added here would reach
    # the client as a contradictory pair.
    assert "Connection" not in response.headers
    assert "Keep-Alive" not in response.headers

    # An OPTIONS answered by Flask's route machinery would carry ``Allow`` and
    # no body; this one carries the 14-byte body, which is what proves the
    # answer came from the request hook rather than from routing.
    assert "Allow" not in response.headers


@pytest.mark.parametrize("path", PATHS)
def test_head_has_no_body_and_no_content_length(client, path):
    response = client.open(path, method=HEAD_METHOD)

    assert response.status_code == 200
    # Framework-guaranteed rather than evidence about ``app.py``: werkzeug's
    # ``Response.get_app_iter`` yields nothing for HEAD, so this line cannot
    # fail while the application returns a Response. The in-process HEAD claim
    # rests on the ``Content-Length`` absence below, and the wire body is
    # proven in
    # ``tests/test_process.py::test_head_has_no_content_length_and_no_body``.
    assert response.data == b""

    # Node framed HEAD without a length. Dropping the header is not enough on
    # its own — the response still holds a body, so the automatic length pass
    # would restore ``Content-Length: 14`` unless it is switched off as well.
    assert "Content-Length" not in response.headers
    assert "Transfer-Encoding" not in response.headers
    assert "Content-Type" not in response.headers
    # Another serving-layer property that cannot fail in process; proven on the
    # same wire test named above.
    assert "Server" not in response.headers


def test_the_response_is_identical_for_every_method_and_path(client):
    # One distinct answer for the whole matrix is the assertion that there is
    # no route table: a stray 404, a 405 or a framework-handled OPTIONS would
    # add a second member to this set. The header snapshot is part of each
    # member, so a branch that differed only in its headers adds one too.
    answered = set()
    for method in NON_HEAD_METHODS:
        for path in PATHS:
            response = client.open(path, method=method)
            answered.add(
                (
                    response.status_code,
                    bytes(response.data),
                    header_snapshot(response),
                )
            )

    assert answered == {(200, EXPECTED_BODY, EXPECTED_HEADERS)}

    # HEAD is legitimately body-less and, in process, header-less, so it is
    # compared to its own single answer.
    for path in PATHS:
        response = client.open(path, method=HEAD_METHOD)
        identity = (
            response.status_code,
            bytes(response.data),
            header_snapshot(response),
        )
        assert identity == (200, b"", ())


class UnreadableBody:
    """A ``wsgi.input`` stream that makes reading the request body a failure.

    A body that is merely present proves nothing: an implementation that read
    and discarded it would return the same ``200`` and the same bytes. This
    stream turns consumption into an ``AssertionError`` that names itself, and
    counts every attempt, so "never read" is asserted rather than inferred.
    """

    def __init__(self):
        self.reads = 0

    def _refuse(self):
        self.reads += 1
        raise AssertionError("the application read the request body")

    def read(self, *args, **kwargs):
        self._refuse()

    def readline(self, *args, **kwargs):
        self._refuse()

    def readlines(self, *args, **kwargs):
        self._refuse()

    def __iter__(self):
        self._refuse()


def test_declared_one_megabyte_body_is_never_read(client):
    body = UnreadableBody()
    # ``EnvironBuilder`` applies ``environ_overrides`` last, so the stream
    # takes the place of the builder's own empty buffer and the declared length
    # stands.
    response = client.post(
        "/",
        environ_overrides={
            "CONTENT_LENGTH": str(1024 * 1024),
            "wsgi.input": body,
        },
    )

    assert body.reads == 0
    assert response.status_code == 200
    assert len(response.data) == 14
    assert response.data == EXPECTED_BODY


def test_declared_chunked_body_is_never_read(client):
    # The request announces ``Transfer-Encoding: chunked`` and leaves its body
    # unread rather than carrying a chunk-framed stream:
    # ``wsgi.input_terminated`` is what werkzeug's serving layer sets for a
    # chunked request (``make_environ`` in ``werkzeug/serving.py``), so this
    # environ models those surroundings and the body would be reachable if
    # anything asked for it.
    body = UnreadableBody()
    response = client.post(
        "/",
        headers={"Transfer-Encoding": "chunked"},
        environ_overrides={"wsgi.input_terminated": True, "wsgi.input": body},
    )

    assert body.reads == 0
    assert response.status_code == 200
    assert len(response.data) == 14
    assert response.data == EXPECTED_BODY


def test_request_headers_do_not_change_the_response(client):
    # Synthetic placeholders: the application inspects no header at all, so no
    # credential value belongs in a test.
    plain = client.get("/")
    response = client.get(
        "/",
        headers={
            "Authorization": "Bearer placeholder-not-a-real-token",
            "Cookie": "session=placeholder",
            "Accept": "application/json",
        },
    )

    assert response.status_code == 200
    assert response.data == EXPECTED_BODY
    # The whole response is compared with a plain GET rather than one header
    # absence: a negotiated media type, a different length or any added header
    # shows up here as a differing snapshot.
    assert header_snapshot(response) == header_snapshot(plain)


def test_the_serving_layer_bounds_an_idle_connection():
    # A connection that never completes its request must not hold a serving
    # thread for ever: the handler carries the bound Node applied.
    assert ParityRequestHandler.timeout == EXPECTED_IDLE_TIMEOUT
