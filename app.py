"""A constant HTTP responder: one answer for every request it receives.

Every request is answered with status 200, the same 14 body bytes and the same
framing headers; HEAD is framed without a length and without a body. No
property of the request selects the answer, and no request body is ever read.
The first hook below returns it before routing is consulted, so no 404, 405 or
automatic OPTIONS answer can replace it, and the second hook shapes the
headers. One startup line is printed once the socket binds, and nothing is
printed per request. The contract is fixed by ``tests/test_parity.py`` and
``tests/test_process.py``, which assert it against their own literal values.

Everything the framework offers for free — routing, media types, request
parsing, configuration — is left unused, because the original had none of it.

Importing this module binds nothing: the server is created inside :func:`main`.
"""

try:
    import http.client
    import logging
    import signal

    from flask import Flask, Response, request
    from werkzeug.serving import WSGIRequestHandler, make_server
except KeyboardInterrupt:
    # An interrupt raised while this module is still importing is a shutdown
    # request, not an error: exit 0 with nothing on either stream, where an
    # unhandled KeyboardInterrupt would print a traceback and die by SIGINT.
    raise SystemExit(0) from None


def _end_on_interrupt(signum, frame):
    """End the process silently with status 0, as an interrupt should."""
    raise SystemExit(0)


if __name__ == "__main__":
    # Registered as soon as this module runs as the entrypoint, before the
    # application is built and before main() runs, so an interrupt is silent
    # from here on. Only the entrypoint gets it: an importer's own SIGINT
    # handling must not be replaced, and an interrupt during the imports above
    # is answered by their except clause. SIGTERM keeps its default action, so
    # it still ends the process by the signal itself.
    signal.signal(signal.SIGINT, _end_on_interrupt)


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

# The default static_folder registers an implicit /static/<path> file route,
# so the route table would be empty only while the hook answers every request
# first. Disabling it makes the empty table a property of the construction.
app = Flask(__name__, static_folder=None)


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


# The stdlib parser holds every header line it reads, the blank line that
# ends the block included, and the serving layer answers "431 Too many
# headers" once that count passes the private ``http.client._MAXHEADERS``,
# before any application code runs. The cap therefore admits one line fewer
# than its value, and the default of 100 admits 99.
#
# The source sets no ``server.maxHeadersCount``, so its Node 22 runtime
# applied its own ceiling of 1000 header lines and refused the 1001st with
# the same 431. The 2000 that the Node documentation gives for that option
# applies only to a server that sets it, so it is not the boundary of the
# source's runtime.
#
# A cap of 2001 admits 2000 lines, which covers every count the source
# served. A request past that count gets the serving layer's own page rather
# than an answer this application codes, parser-level rejections being an
# accepted difference rather than emulated behaviour.
#
# This is the port's one dependence on a private CPython name, and the guard
# below makes a rename of it fail loudly rather than leave the cap at 99
# admitted lines in silence. The write happens once, at import, before any
# serving thread exists, and is never repeated; a process that imports this
# module raises its own interpreter's cap with it, which is why the test
# modules see the raised value.
if not hasattr(http.client, "_MAXHEADERS"):
    raise RuntimeError(
        "http.client._MAXHEADERS is missing: this interpreter renamed the "
        "parser's private header cap, so the serving layer's ceiling cannot "
        "be raised"
    )
http.client._MAXHEADERS = 2001


class ParityRequestHandler(WSGIRequestHandler):
    """Trim the serving layer to the output the original produced.

    Every override here belongs to the serving layer, never to the
    application. ``send_header`` drops the single ``Server`` keyword that
    ``send_response`` would otherwise write alongside ``Date``. The access log
    and the error log are both silenced: the original printed nothing per
    request, and the inherited error path would echo a malformed request line,
    caller-supplied text with its query string, to stderr. ``timeout``
    restores the bound Node's 60-second ``headersTimeout`` put on a connection
    that never finishes its headers: socketserver applies it to each request
    socket, so a silent one cannot hold a worker thread for ever; an expiry
    reaches the silenced error path, not stderr. A request the parser read as
    HTTP/0.9 is answered rather than refused. Its version is raised to the
    serving layer's own before the reply is written, so the status line and
    the headers that version suppresses survive: the client gets the framed
    reply the original sent, where a refusal would reject a request it served.
    A line that names no version is completed before the parser reads it,
    because the original answered every method on such a line.
    ``handle_expect_100`` writes nothing, leaving the one ``100 Continue``
    frame ``run_wsgi`` sends ahead of the reply.

    No connection header is emitted from the application: this serving layer
    appends its own ``Connection: close`` after the application's headers, so
    adding ``Connection: keep-alive`` and ``Keep-Alive: timeout=5`` would send
    a duplicate, contradictory pair and leave a client unable to tell whether
    the socket will be reused.
    """

    timeout = 60

    def parse_request(self):
        # A request line that names no version is read as HTTP/0.9, which
        # suppresses the status line and every header, and the parser accepts
        # only GET on such a line: every other method would be refused before
        # the application ran, though the original answered all of them that
        # way. Making the assumed version explicit lifts that rule and changes
        # nothing else, since the method, the target and the header block stay
        # exactly as sent.
        requestline = self.raw_requestline.decode("iso-8859-1")
        if len(requestline.split()) == 2:
            self.raw_requestline = (
                requestline.rstrip("\r\n") + " HTTP/0.9\r\n"
            ).encode("iso-8859-1")
        # The parser's own refusals stand, and each is already sent as its
        # framed page: a line without two tokens, a version token it cannot
        # read and a header block past its ceiling are answered before this
        # returns.
        if not super().parse_request():
            return False
        # A version below HTTP/1.0 would put a bare body on the wire, because
        # that version suppresses the status line and every header. Raising it
        # to the serving layer's own keeps both, which is the framed reply the
        # original sent to the same request; refusing here instead would
        # reject a request the original served.
        if self.request_version < "HTTP/1.0":
            self.request_version = self.protocol_version
        return True

    def send_error(self, code, message=None, explain=None):
        # The error page is framed by the version the request carried, so a
        # request refused before it named one would be sent with no status line
        # and no headers at all. The serving layer's own version makes the page
        # a parseable response, which is what the original's 400 was.
        if getattr(self, "request_version", "") < "HTTP/1.0":
            self.request_version = self.protocol_version
        super().send_error(code, message, explain)

    def handle_expect_100(self):
        return True

    def log_request(self, code="-", size="-"):
        pass

    def log_error(self, format, *args):
        # The inherited error path puts the rejected request line here.
        pass

    def log_message(self, format, *args):
        # log_error forwards here, so both entries are closed.
        pass

    def send_header(self, keyword, value):
        if keyword.lower() == "server":
            return
        super().send_header(keyword, value)


def _discard_request_error(request, client_address):
    """Write nothing where socketserver prints a failed request traceback."""


def main():
    """Bind the literal socket, announce it once, and serve until signalled."""
    # The process prints one line in its lifetime, so the serving layer's own
    # output is closed here: the level silences the development-server banner
    # and the access log, and the null handler stops the framework adding a
    # stderr handler of its own on first use, which is what would otherwise
    # carry the diagnostic for an exception it caught itself. A bind conflict
    # still writes its diagnostic to stderr, because that text is printed
    # directly rather than logged.
    werkzeug_logger = logging.getLogger("werkzeug")
    werkzeug_logger.setLevel(logging.ERROR)
    werkzeug_logger.addHandler(logging.NullHandler())

    # make_server binds during construction, so a busy port raises here and the
    # startup line below is never printed: a supervisor that waits for the line
    # never sees one from a process that failed to bind. The framework's own
    # development runner is bypassed for this reason — its banner and its
    # reloader (a forked child that prints again) would break that contract.
    server = make_server(
        HOST, PORT, app, threaded=True, request_handler=ParityRequestHandler
    )
    # socketserver would print a failed request's traceback, which the
    # original never produced.
    server.handle_error = _discard_request_error
    print(STARTUP_LINE, flush=True)

    # As the entrypoint, SIGINT is answered by the module-scope handler, so
    # this clause covers the other caller: a module that imports this file and
    # calls main() itself, where that handler is deliberately not installed.
    # No handler exists for SIGTERM, matching the original, so SIGTERM still
    # ends the process immediately with no drain and no shutdown line.
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
