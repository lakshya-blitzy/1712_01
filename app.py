"""Python 3 / Flask port of ``server (1).js``.

The Node original answers every request with one constant and never inspects
the request it received::

    require('http').createServer((req, res) => {
      res.end('Hello, World!\\n');
    }).listen(3000, () => console.log('Server running at http://127.0.0.1:3000/'));

The port preserves that observable contract exactly: status 200, the same 14
body bytes, the same framing headers and the same absences, one startup line
after the socket binds, and no output per request. Everything the framework
offers for free — routing, media types, request parsing, configuration — is
left unused, because the original had none of it.

Importing this module binds nothing: the server is created inside :func:`main`.
"""

import logging

from flask import Flask, Response, request
from werkzeug.serving import WSGIRequestHandler, make_server

# The whole content of the service: 14 bytes, byte-identical to the Node body,
# kept as bytes so no charset can change its length on the wire.
BODY = b"Hello, World!\n"

# ``listen(3000)`` with no host argument binds every interface; the port is the
# source's literal and is deliberately not configurable.
HOST = "0.0.0.0"
PORT = 3000

# The startup text names 127.0.0.1 even though the bind is on all interfaces:
# that is the original's line, kept verbatim. It is derived from PORT so the
# number exists once.
STARTUP_LINE = f"Server running at http://127.0.0.1:{PORT}/"

app = Flask(__name__)


@app.before_request
def answer_everything():
    """Answer every method on every path, before routing is consulted.

    A hook rather than a catch-all route: Flask records a routing failure and
    re-raises it during dispatch, so returning here keeps its 404, 405 and
    automatic OPTIONS handling out of the contract, and a path the router
    cannot decode still gets this same answer. The original read no method,
    path, query, header or body, so no request property may reach the reply.
    """
    return Response(BODY, status=200)


@app.after_request
def shape_headers(resp):
    """Reproduce the header set Node derived from a body-only ``res.end``.

    Flask always builds a Content-Type, so it is removed rather than merely
    omitted. Every non-HEAD response carries an explicit length: without one
    the serving layer falls back to chunked framing, which it applies even to
    an HTTP/1.0 response, where a client cannot parse it. HEAD must carry no
    length, and dropping the header alone is not enough — the response still
    holds a body, so the serving layer's later header pass would re-derive it
    unless automatic length setting is switched off for that response.
    """
    resp.headers.pop("Content-Type", None)
    if request.method == "HEAD":
        resp.headers.pop("Content-Length", None)
        resp.automatically_set_content_length = False
    else:
        resp.headers["Content-Length"] = str(len(BODY))
    return resp


class ParityRequestHandler(WSGIRequestHandler):
    """Strip the two pieces of output the original never produced.

    Both belong to the serving layer instead of the application: ``Server`` is
    written by ``send_response`` alongside ``Date``, and the per-request access
    log comes from the same method. The overrides are kept this narrow so error
    diagnostics still reach stderr.

    No connection header is emitted from the application: this serving layer
    appends its own ``Connection: close`` after the application's headers, so
    adding ``Connection: keep-alive`` and ``Keep-Alive: timeout=5`` would send a
    duplicate, contradictory pair and leave a client unable to tell whether the
    socket will be reused.
    """

    def log_request(self, code="-", size="-"):
        pass

    def send_header(self, keyword, value):
        if keyword.lower() == "server":
            return
        super().send_header(keyword, value)


def main():
    """Bind the literal socket, announce it once, and serve until signalled."""
    # Silences the development-server banner; nothing else may be logged either,
    # because the process prints exactly one line for its whole lifetime.
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    # make_server binds during construction, so a busy port raises here and the
    # startup line below is never printed: a supervisor that waits for the line
    # never sees one from a process that failed to bind. The framework's own
    # development runner is bypassed for this reason — its banner and its
    # reloader (a forked child that prints again) would break that contract.
    server = make_server(
        HOST, PORT, app, threaded=True, request_handler=ParityRequestHandler
    )
    print(STARTUP_LINE, flush=True)

    # No signal handler is installed, matching the original: SIGTERM must end
    # the process immediately, with no drain and no shutdown line.
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
