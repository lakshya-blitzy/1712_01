"""In-process assertions on the contract the ported responder must preserve.

Every request here is answered by ``app.py``'s WSGI callable through Flask's
test client, so no socket is opened and port 3000 is never bound: this module
passes while another process holds the port. The expected values are literals
written out in this file rather than imported from the application, so a change
to ``app.py`` cannot silently rewrite the expectation it is checked against.
Headers produced by the serving layer rather than by the application — ``Date``,
``Server`` and ``Connection: close`` — never appear in an in-process response
and are asserted in ``tests/test_process.py`` instead.
"""

import sys
from pathlib import Path

import pytest

# ``pytest tests/test_parity.py`` puts ``tests/`` on ``sys.path``, not the
# repository root, so the root is prepended before the application is imported.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import app as flask_app  # noqa: E402

# The whole response of ``server (1).js``: ``res.end('Hello, World!\n')``.
EXPECTED_BODY = b"Hello, World!\n"
EXPECTED_LENGTH = "14"

# Every method the Node listener answered, including the two a route table would
# refuse or handle itself.
NON_HEAD_METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "TRACE")
PATHS = ("/", "/admin/nested?x=1", "/.env")
HEAD_METHOD = "HEAD"


@pytest.fixture()
def client():
    """A fresh in-process client per test; nothing it does reaches a socket."""
    return flask_app.test_client()


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("method", NON_HEAD_METHODS)
def test_every_non_head_method_and_path_is_answered_identically(client, method, path):
    response = client.open(path, method=method)

    assert response.status_code == 200
    assert response.data == EXPECTED_BODY
    # Asserted separately from the bytes so a length regression names itself.
    assert len(response.data) == 14
    assert response.headers["Content-Length"] == EXPECTED_LENGTH

    # The listener set no header, so the Node runtime derived none of these and
    # the port must not emit them either.
    assert "Content-Type" not in response.headers
    assert "Server" not in response.headers
    assert "Transfer-Encoding" not in response.headers

    # Connection headers belong to the serving layer: it appends its own
    # ``Connection: close``, so anything the application added here would reach
    # the client as a contradictory pair.
    assert "Connection" not in response.headers
    assert "Keep-Alive" not in response.headers

    # An OPTIONS answered by Flask's route machinery would carry ``Allow`` and no
    # body; this one carries the 14-byte body, which is what proves the answer
    # came from the request hook rather than from routing.
    assert "Allow" not in response.headers


@pytest.mark.parametrize("path", PATHS)
def test_head_has_no_body_and_no_content_length(client, path):
    response = client.open(path, method=HEAD_METHOD)

    assert response.status_code == 200
    assert response.data == b""

    # Node framed HEAD without a length. Dropping the header is not enough on
    # its own — the response still holds a body, so the automatic length pass
    # would restore ``Content-Length: 14`` unless it is switched off as well.
    assert "Content-Length" not in response.headers
    assert "Content-Type" not in response.headers
    assert "Server" not in response.headers


def test_the_response_is_identical_for_every_method_and_path(client):
    # One distinct answer for the whole matrix is the assertion that there is no
    # route table: a stray 404, a 405 or a framework-handled OPTIONS would add a
    # second member to this set.
    answered = set()
    for method in NON_HEAD_METHODS:
        for path in PATHS:
            response = client.open(path, method=method)
            answered.add((response.status_code, bytes(response.data)))

    assert answered == {(200, EXPECTED_BODY)}

    # HEAD is legitimately body-less, so it is compared to its own single answer.
    for path in PATHS:
        response = client.open(path, method=HEAD_METHOD)
        assert (response.status_code, bytes(response.data)) == (200, b"")


def test_declared_one_megabyte_body_is_never_read(client):
    response = client.post("/", data=b"x" * (1024 * 1024), content_type="text/plain")

    assert response.status_code == 200
    assert len(response.data) == 14
    assert response.data == EXPECTED_BODY


def test_chunked_body_is_never_read(client):
    response = client.post(
        "/", data=b"chunkchunkchunk", headers={"Transfer-Encoding": "chunked"}
    )

    assert response.status_code == 200
    assert len(response.data) == 14
    assert response.data == EXPECTED_BODY


def test_request_headers_do_not_change_the_response(client):
    # Synthetic placeholders: the application inspects no header at all, so no
    # credential value belongs in a test.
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
    # An absent Content-Type is what proves ``Accept`` drove no negotiation.
    assert "Content-Type" not in response.headers
