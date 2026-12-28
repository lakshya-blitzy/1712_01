# Hello, World! responder — a Python 3 / Flask port of `server (1).js`

This service is one HTTP listener on TCP port 3000. It answers every request — every method, every path, every query, with or without headers or a body — with status `200`, and for every method except `HEAD` with exactly 14 bytes, `Hello, World!\n`; `HEAD` receives the same status and headers with no body and no `Content-Length`, as the contract table's HEAD row states. It declares no route, reads nothing from the request, authenticates nobody, persists nothing and reads no configuration, because the five-line Node source it ports does none of those things and the port preserves that contract instead of widening it. The implementation is `app.py`; `server (1).js` is retained byte-identical as the behavioural reference the port is measured against, and no delivered command and no test executes it.

## Requirements

| Requirement | Detail |
| --- | --- |
| Python interpreter | CPython 3.12.3, the version this port was validated on; `python3 --version` confirms the one you have. The pins require at least 3.11 (`SQLAlchemy 2.1.10`), so any interpreter from 3.11 up satisfies every floor and nothing higher is required. |
| TCP port 3000 | Must be free. The port is a literal in `app.py` and has no override, so one process at a time can serve it on a host. |
| `psql` client | Optional, for the seed script only, and it must support `\getenv`: PostgreSQL 15 or newer is the first release whose `psql` has that command. |
| PostgreSQL server | Optional, for the datastore test and the seed script only. The service itself opens no connection. |
| Node.js | Optional, only if you choose to run the original for comparison. Version 22 was used for the measurements in this document. |

No environment variable is needed to build, start or call the service.

## Quick start — Python application

Run these from the repository root, in order:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

On Windows PowerShell the third line is:

```powershell
.venv\Scripts\Activate.ps1
```

On Windows the other lines keep their meaning but change spelling: use `py -3 --version` and `py -3 -m venv .venv` (or `python` instead of `py -3` where it is on `PATH`), because `python3` is not normally a command there; once the environment is active, `pip` is that environment's own `.venv\Scripts\pip.exe`, and `python app.py` is unchanged.

The prompt shows `(.venv)` once the environment is active, and every later command in this document assumes it still is. `deactivate` leaves it. The virtual environment is not ceremony: the response framing, the header set and the HEAD behaviour this port must preserve are Werkzeug's behaviour at the pinned version, so the pins are installed as written and not upgraded.

A successful bind prints exactly one line, and nothing else for the lifetime of the process:

```text
Server running at http://127.0.0.1:3000/
```

That line is printed **after** the socket binds, so it is a readiness signal: a supervisor can wait for it, and a process that failed to bind never prints it. If the port is already taken the process exits with code `1`, prints nothing on stdout, and writes a diagnostic to stderr; it does not retry. Stop the service with `Ctrl+C`; it ends immediately and prints no farewell line.

## Quick start — the original Node application, and its unmet prerequisite

The committed `server (1).js` **does not start as it stands.** Its first line is `const _ = require('lodash');`, that binding is never read anywhere in the file, and the repository contains no `package.json` and no `node_modules` — so `node "server (1).js"` fails with `Cannot find module 'lodash'` and exit code `1`. Nothing in this repository installs it, so the command fails until a `lodash` resolves from a `node_modules` directory of your own:

```bash
node "server (1).js"
```

The quotes around the file name are mandatory: it contains a space and parentheses. The file is retained purely as the behavioural reference for the port — no delivered command and no test runs it — and installing `lodash` is a decision about your own working tree, not a prerequisite of this repository. This document therefore does not install it: an `npm install lodash` would add an unpinned third-party package, and a floating version, to a tree that pins every other version it names. If you want to run the file for comparison, pin the version you install explicitly and run the install in a scratch directory — run in the repository root, `npm` writes `node_modules/` into the checkout and, because this repository has no manifest, also creates a `package.json` and a `package-lock.json` there.

## Verification with curl

With the service running, these four requests establish the contract:

```bash
curl -sS -D - http://127.0.0.1:3000/
curl -sS -I http://127.0.0.1:3000/
curl -sS -D - http://127.0.0.1:3000/admin/nested?x=1
curl -sS --http1.0 -D - http://127.0.0.1:3000/
```

The first returns:

```text
HTTP/1.1 200 OK
Date: ...
Content-Length: 14
Connection: close

Hello, World!
```

`Date` changes on every response and is shown here as `...`; the other lines are the same every time. Reading that reply:

- **The absence of `Content-Type` and `Server` is the correct result, not a defect.** Neither header ever appeared in the original, and neither is sent here.
- `Connection: close` is expected: the serving layer ends every connection after the reply, so the header is truthful and the client connects again for the next request.
- The body is exactly `Hello, World!` followed by one newline — 14 bytes, matching `Content-Length: 14`.
- The nested path with a query string returns the identical reply, because no path is routed and no query is parsed.

The second command sends HEAD: the reply carries headers only, with **no `Content-Length`** and a zero-byte body. The fourth sends an HTTP/1.0 request: the same 14 bytes, again with `Content-Length: 14` and `Connection: close`.

Every method is answered identically. This loop prints eight `200`s, one per method:

```bash
for m in GET HEAD POST PUT DELETE PATCH OPTIONS TRACE; do curl -sS -o /dev/null -w "%{http_code} " -X "$m" http://127.0.0.1:3000/x; done; echo
```

Two entries in that list are deliberate. `HEAD` returns headers only, so `curl` finishes when the server closes the connection instead of waiting for a body that never comes. `OPTIONS` returns the 14-byte body rather than an `Allow` list, which is what shows the reply comes from the request hook and not from a framework's method handling.

## Ready-to-run curl example with the `Authorization` header

QA can copy and paste this line as it stands:

```bash
curl -sS -D - -H "Authorization: Bearer $A_API_TOKEN" http://127.0.0.1:3000/
```

It runs without editing because the **shell** expands `$A_API_TOKEN` from the reader's own environment at the moment of the call. Two facts about it matter:

- The application **ignores every request header.** The `Authorization` header reaches the server and is discarded before the reply is written. It is in the example so the command matches how QA calls the service, not because it changes anything.
- A `200` therefore says nothing about whether the token is valid. This service validates no credential, so do not read the status as an authentication result.

## Contract — the behaviour that must not change

| Item | Required result |
| --- | --- |
| Bind | All interfaces, TCP 3000, process stays resident. |
| Status | `HTTP/1.1 200 OK` for every request, including one sent as HTTP/1.0. |
| Body | Exactly 14 bytes, `Hello, World!\n`. |
| Normal response headers | `Date` present, `Content-Length: 14`; **no `Content-Type`**, **no `Server`**. |
| HEAD | `Date` and connection headers only; **no `Content-Length`**; zero body bytes. |
| Methods and paths | GET, POST, PUT, DELETE, PATCH, OPTIONS and TRACE on any path or query return `200` with the same 14 bytes; HEAD returns `200` with headers only and zero body bytes, as the HEAD row above states: no 404, no 405, no automatic `OPTIONS` handling. |
| Request body | Never read; a 1 MB declared body and a chunked body each still return `200` and 14 bytes. |
| Startup output | Exactly one stdout line, `Server running at http://127.0.0.1:3000/`, written after the bind; nothing per request. |
| Bind conflict | No stdout line, a diagnostic on stderr, exit code `1`, no retry. |
| `SIGTERM` | Immediate process death, no shutdown line. |
| `SIGINT` (`Ctrl+C`) | Exit code `0` with nothing printed on stdout or stderr, and no shutdown line. |

## Accepted differences from the Node original

Four, each with the reason it is accepted. None of them is a defect to repair.

1. **Connection handling.** The Python serving layer appends its own `Connection: close` after the application's headers and disables HTTP/1.1 keep-alive. The application could emit `Connection: keep-alive` and `Keep-Alive: timeout=5`, but the client would then receive a contradictory pair and could not tell whether the socket would be reused. The Python port therefore emits neither and lets the single truthful `Connection: close` stand, so a client reconnects instead of waiting on a socket the server will not reuse. Status, body and the remaining headers are unchanged. Changing server does not close the gap: the alternatives measured either refuse a hop-by-hop header from a WSGI application outright or add their own `Server` header and an HTTP/1.0 status line.
2. **Parser-level rejections.** Which requests are *accepted at all* is decided by the runtime's HTTP parser in both stacks, and neither the original nor the Python port expresses that decision. Node answers `400` to a non-standard method token or a missing `Host`, and `431` to a header block too large in bytes or in count; the Python serving layer accepts the `400` cases, and the application answers them `200`. Header count is refused on this side as well, above the original's ceiling: `app.py` raises the stdlib parser's threshold to 2001 at import, so 2000 header lines are served, 2001 gets the same `431`, and a block oversized in bytes rather than in count still gets `200`, provided no single header line — counting its terminating CRLF — exceeds the parser's 65,536-byte line limit; a longer line is refused with `431 Line too long`. Reproducing the other rejections would mean coding a rejection set the original never contained. No request the original served successfully receives a different answer.
3. **HTTP/1.0 framing.** The original delimited an HTTP/1.0 response body by closing the connection, with no length. The Python port sends `Content-Length: 14` and closes. Declining to set a length would make the serving layer fall back to chunked transfer encoding, which is invalid in an HTTP/1.0 response and would corrupt the body for such a client.
4. **Failure and exit details.** The bind-conflict diagnostic is the serving layer's text rather than Node's uncaught-exception stack, and an interrupt (`Ctrl+C`) exits `0` rather than dying by a signal. Exit code `1` on a busy port, silence on stdout and immediacy are all preserved.

## Configuration Reference — Part A (application and API access)

| Name | Purpose | Expected format | Where the value is held |
| --- | --- | --- | --- |
| `A_API_TOKEN` | Bearer token the QA curl example above passes in the `Authorization` header. The service never reads it, so it authenticates nothing and a `200` says nothing about it. | `non_empty` — a non-empty string whose first and last characters are not whitespace | The reader's shell environment only. |
| `Z_UNUSED_KEY` | Recorded so the configuration check reports it like every other manifest entry. No application code and no test reads it. | `non_empty`; **optional** — its absence cannot fail the check | The reader's shell environment only. |

**The application reads no environment variable at all**: the host and the port are literals in `app.py`. Part A therefore documents the tooling and the QA command around the service, never the service itself.

## Configuration Reference — Part B (datastore access)

| Name | Purpose | Expected format | Where the value is held |
| --- | --- | --- | --- |
| `B_DB_PASSWORD` | **Secret.** Password for the PostgreSQL role named by `DB_USER`. Read at run time by `tests/test_db_integration.py` when it composes its connection URL, and by `seed.sql` through psql's `\getenv`. | `non_empty` — a non-empty string whose first and last characters are not whitespace | The reader's shell environment only. |
| `DB_HOST` | Hostname of the PostgreSQL server the datastore test connects to. | `hostname` — a non-empty string containing no whitespace and no `://` | The reader's shell environment only. |
| `DB_PORT` | TCP port of that server. | `port` — ASCII digits only, forming an integer from 1 to 65535 | The reader's shell environment only. |
| `DB_USER` | PostgreSQL role the datastore test authenticates as; that role's password is `B_DB_PASSWORD`. | `non_empty` | The reader's shell environment only. |
| `DB_NAME` | Database the datastore test connects to. `seed.sql` reads no database name — it lets `psql` choose the database from its own connection defaults — so point `psql` at this database yourself when you run the seed. | `non_empty` | The reader's shell environment only. |

`app.py` has no data path — it imports no driver, opens no connection and issues no query — so Part B is inert for the running service and matters only to the datastore test and the seed script.

The request behind this document asked for the first half of each value in Part A and the second half in Part B. That is deliberately not done in any form: two halves of one value reconstruct it exactly. Each part lists names, purposes, formats and holders, and no fragment of any value appears anywhere in this repository.

## Configuration check

The check reports whether the configuration names are present and shaped as expected:

```bash
python scripts/check_config.py
```

The script takes no arguments and no options, so run it bare as shown: any argument, `--help` included, is unrecognised and exits `2`. It reads `config/required_env.json`, resolved from the script's own location so the current directory does not matter, and prints one line per manifest entry in manifest order:

```text
NAME: present
NAME: absent
NAME: malformed
```

| Verdict | Meaning |
| --- | --- |
| `present` | The name is set and its value satisfies the format its own manifest entry names. |
| `absent` | The name is not set at all. |
| `malformed` | The name is set but its value fails that format. An empty value is `malformed`, not `absent`. |

| Exit code | Meaning |
| --- | --- |
| `0` | Every non-optional entry is `present`; the check passed. |
| `1` | Drift: at least one non-optional entry is `absent` or `malformed`. |
| `2` | The check could not run: an argument it does not recognise was supplied, or the manifest is missing, unreadable, not valid JSON, or not shaped as its schema requires — the document is not a JSON object, `schema_version` is not the integer `1`, `formats` is not an object, `variables` is not an array or is an empty array (a manifest that declares no variables), an entry is not an object, an entry carries a key the manifest does not define, an entry lacks a valid `name` or repeats one, an entry lacks a valid `purpose` or `format`, `secret` or `optional` is not boolean, or an entry names a format the manifest does not declare or the script does not support. |

`Z_UNUSED_KEY` is the only optional entry, so its absence never fails the run. On a host where the datastore is not configured, the four datastore names report `absent` and the script exits `1`; that is the expected outcome, not a defect. The check reports presence and coarse format only: it prints **no value, no length, no character window and no digest**, so its output can be shared as it stands. A length and a first-four/last-four window are partial disclosures that survive masking, and value-level drift — "has this secret changed since the last run?" — cannot be evidenced without persisting a value-derived form of the secret, so it is not attempted here. The durable substitute for that question is the secrets manager's own version or rotation metadata for each name, which lives outside this repository.

If you export the seven names to run this check, unset them once it has finished: an exported value is readable by the same user from that shell's and every later process's environment (`/proc/<pid>/environ` on Linux, `ps eww` for a nearer listing), and a value typed into an `export` is written to the shell's history file as well — the same exposure the seed section below describes for its own block. The Hindi guide carries the same command in its configuration-check section:

```bash
unset A_API_TOKEN B_DB_PASSWORD DB_HOST DB_PORT DB_USER DB_NAME Z_UNUSED_KEY
```

A later step that needs these names — the datastore test or the seed — exports them again just before it runs, and clears them when it is done.

## Seed script

`seed.sql` is a bootstrap script that only an operator runs:

```bash
export B_DB_PASSWORD="<B_DB_PASSWORD>"
export PGHOST="<DB_HOST>"
export PGPORT="<DB_PORT>"
export PGUSER="<DB_USER>"
export PGDATABASE="<DB_NAME>"
export PGPASSWORD="<B_DB_PASSWORD>"
psql -f seed.sql
unset B_DB_PASSWORD PGPASSWORD
```

It creates `app_user (username text primary key, password text not null)` if it is absent, reads the password with `\getenv admin_password B_DB_PASSWORD`, interpolates it into the statement as `:'admin_password'`, and upserts the `admin` row. It is idempotent: running it again leaves one `admin` row and rotates its password.

The block gives `psql` its connection settings and its password while keeping the credential out of every file here. `B_DB_PASSWORD` is the variable the script's `\getenv` reads; the four `PG*` settings map onto the same four datastore names `tests/test_db_integration.py` reads — `PGHOST` for `DB_HOST`, `PGPORT` for `DB_PORT`, `PGUSER` for `DB_USER` and `PGDATABASE` for `DB_NAME` — and `PGPASSWORD` carries the password. Each `<...>` is a placeholder for the value your environment holds, taken from your secrets manager and never written into a file in this repository. `psql` does **not** read the four `DB_*` names — they are this repository's tooling vocabulary, not libpq's — so with nothing supplied it falls back to its own defaults (local socket, OS user, a database of that name), which is not the target; the same four settings can instead be given as flags: `psql -h <DB_HOST> -p <DB_PORT> -U <DB_USER> -d <DB_NAME> -f seed.sql`. Run the command from the repository root, because `seed.sql` is a relative path. The password reaches `psql` through the environment and never as an argument, so it stays off the `psql` command line and out of its argument list. It does **not** stay out of the process environment, and saying so would understate what the block above creates: an exported value is readable from the shell's and `psql`'s environment by the same user (`/proc/<pid>/environ` on Linux, `ps eww` for a nearer listing), and a value typed into an `export` is written to the shell's history file as well. The `unset` on the last line clears `B_DB_PASSWORD` and `PGPASSWORD` once the seed has run. Exporting `B_DB_PASSWORD` is not optional: `\getenv` reads it from `psql`'s environment, and the script exits non-zero without it. The second copy in `PGPASSWORD` is optional — leave that line out and `psql` asks for the connection password at the terminal instead, or take it from `~/.pgpass`, which `psql` requires to be readable by you alone — so the value never has to sit in two places at once. `\getenv` reads the value **at run time**, so `seed.sql` itself contains the variable's name and the psql variable, never the value, and the value does reach the server as statement text: the empty-value guard and the `INSERT` both send it, so a server configured with `log_statement` or `log_min_error_statement` records it in the PostgreSQL log — keep statement logging off for the seed run, or run the seed only against a server whose log you control. The script exits non-zero without creating anything when `B_DB_PASSWORD` is unset or empty. It needs a `psql` client that supports `\getenv` (PostgreSQL 15 or newer). Neither the application nor the test suite invokes, imports or depends on it.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Three modules, each stating a different part of the contract:

- `tests/test_parity.py` — in-process assertions through Flask's test client, opening no socket: `200` for every method and path in the matrix, the exact body bytes, `Content-Length: 14`, the absence of `Content-Type`, and the same single answer for the whole matrix. It also sends a 1 MB declared body and a chunked body and asserts 14 bytes come back, because the listener never reads one.
- `tests/test_process.py` — a real child process running `app.py`: the single startup line and no further output across many requests, the headers that reach the socket, HEAD framing, an HTTP/1.0 request, 200 requests at 50-way concurrency all answered identically, a second instance exiting `1` with nothing on stdout, `SIGTERM` ending the process and releasing the port, and `SIGINT` exiting `0` with nothing printed.
- `tests/test_db_integration.py` — datastore connectivity through SQLAlchemy: it composes its URL at run time from `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_NAME` and `B_DB_PASSWORD`, opens one connection, asserts a `SELECT 1` round trip and disposes the engine. When any of the five is unset it **skips**, naming the variables it needs.

The datastore test on its own:

```bash
python -m pytest tests/test_db_integration.py
```

A skip is the expected result on a host where those five names are not set; providing the settings is the way to make it run, and changing the test is not. Its connection URL exists only in the documented shape `postgresql+psycopg://<DB_USER>:<B_DB_PASSWORD>@<DB_HOST>:<DB_PORT>/<DB_NAME>`, assembled at run time with `sqlalchemy.engine.URL.create` so the password renders as `***` in any error message or log.

The suite is **serial by construction**: port 3000 is a literal, so `tests/test_process.py` — the only module that binds it — takes its own claim on the port for its whole session, waits up to a minute for that claim, and then waits up to a further minute for the port itself to be free. A second run of the suite therefore takes its turn behind the first instead of failing on the port; a claim another run still holds when its first minute is up costs only that exclusion, because the module goes on to check the port itself, so it skips its cases — with a reason naming the port and nothing else — only when another process is still holding the port when the second minute is up. Run the suite once at a time anyway, and use no parallel runner such as `pytest-xdist`: the module keeps the literal port to itself for the session, so worker parallelism buys nothing here. `tests/test_parity.py` binds nothing: it drives Flask's test client in process, so it passes even while another process holds the port. Stop any `app.py` you started yourself before running the suite. The parity assertions carry their own literal expected values instead of importing the application's constants, so a change in `app.py` cannot silently rewrite what is asserted.

## Layout

```text
.
├── app.py                       # the implementation: constants, request hooks, ParityRequestHandler, main()
├── requirements.txt             # runtime pins: Flask, Werkzeug
├── requirements-dev.txt         # -r requirements.txt plus pytest, SQLAlchemy, psycopg[binary]
├── README.md                    # this file
├── seed.sql                     # operator-run psql seed; reads the password from the environment at run time
├── config/
│   └── required_env.json        # manifest of variable names, purposes, formats and optionality — no values
├── docs/
│   └── environment-setup.md     # the setup and basic-verification guide, in Hindi
├── scripts/
│   └── check_config.py          # presence-and-format check over the manifest
├── tests/
│   ├── test_parity.py           # in-process contract assertions
│   ├── test_process.py          # process, wire and lifecycle assertions
│   └── test_db_integration.py   # datastore connectivity; skips when its settings are unset
└── server (1).js                # retained behavioural reference; never executed
```

## Secrets

No configuration value is recorded anywhere in this repository — not in any file, in any language, in any encoding. Every artefact carries variable names, purposes and formats. Example values are placeholders such as `<A_API_TOKEN>` and `<B_DB_PASSWORD>`, and shell references such as `$A_API_TOKEN`, which the reader's own environment expands. There is no `.env` file here by design: the service needs no configuration, and the artefacts that document configuration are there for the tooling around it. Keep real values in your environment or your secrets manager, rotate them there, and never copy one into a file, a commit message, an issue or a log in this repository.
