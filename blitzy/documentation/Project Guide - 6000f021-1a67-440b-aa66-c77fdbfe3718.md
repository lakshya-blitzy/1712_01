# 1. Executive Summary

## 1.1 Project Overview

This project replaces the five-line Node.js responder in `server (1).js` with a Python 3 / Flask application that answers every HTTP request exactly as the original did: `200`, the 14-byte body `Hello, World!\n`, `Content-Type` and `Server` absent, HEAD framing without a length or a body, one startup line after the socket binds, and immediate exit on a busy port or a signal. It adds an integration test, a configuration manifest and drift check, a seed script and paired English and Hindi guides that carry configuration names but never values. The HTTP contract is the product; there is no interface.

## 1.2 Completion Status

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'pie1': '#5B39F3', 'pie2': '#FFFFFF', 'pieStrokeColor': '#B23AF2', 'pieOuterStrokeColor': '#B23AF2'}}}%%
pie title Project Completion — 82% Complete
    "Completed Work (124h)" : 124
    "Remaining Work (28h)" : 28
```

| Metric | Value |
|---|---|
| Total Hours | 152h |
| Completed Hours (Baseline: Human with agentic-assist) | 124h |
| Remaining Hours | 28h |
| Completion | 82% (124h ÷ 152h) |

Forty-seven of the forty-eight requirements are complete. The one partial is the value-level half of the configuration-drift requirement, which the specification itself refuses and replaces with a name-and-format check. The remaining 28 hours are production hardening.

## 1.3 Key Accomplishments

- Byte-exact parity: `200` with the 14-byte body and the framing header set for every method and path (29 in-process cases).
- Serving lifecycle: one startup line, per-request silence, bind-conflict exit `1`, silent `SIGINT`, `SIGTERM` death (23 process cases).
- Parser acceptance as the original: 2,000 header lines served and 2,001 refused; a 65,536-byte line served, 65,537 refused.
- Configuration tooling that discloses nothing: a seven-name manifest and `present` / `absent` / `malformed` verdicts with exit `0`, `1`, `2`.
- Datastore path proven on live PostgreSQL: a `SELECT 1` round trip with the driver's own message withheld.
- Operator seed: the admin row from the environment, idempotent, refusing an absent or empty credential.
- Paired documentation: a 261-line README and a 298-line Hindi guide sharing byte-identical command lines.
- `server (1).js` retained byte-identical; no delivered command executes it.

## 1.4 Critical Unresolved Issues

All eight numbered requests are addressed: seven in the substituted form the specification prescribes, the eighth (an environment dump) refused by design. Seven open items remain.

| Issue | Impact | Owner | ETA |
|---|---|---|---|
| Five branches built but asserted only indirectly: the 60-second idle bound's expiry, the header-cap guard's failure path, the discarded request-error hook, and the harness's startup-failure and HEAD stall/late-body diagnostics | A regression in any of them surfaces only at runtime | Engineering | Next sprint |
| Four Windows-only behaviours never executed: the `SIGTERM` exit-status branch, the `SIGINT` skip, the no-`fcntl` fallback and the PowerShell command spellings | Unverified on that platform | Engineering | When a Windows host exists |
| No per-connection header-block byte bound: a client may send up to 2,000 header lines of up to 65,536 bytes each | Memory pressure from a hostile client on an all-interfaces listener | Engineering / Security | Next sprint |
| A serving-layer fault leaves no in-process trace (access log, error log and request-thread tracebacks are all suppressed) | Diagnosis needs instrumentation | Operations / Engineering | Next sprint |
| Seed: a whitespace-only credential is accepted, and a destination schema's own trigger can still print the row value in a primary message | Credential disclosure on a mistyped destination schema | DBA / Engineering | Backlog |
| No coverage tool, linter or CI configuration exists — the repository declares five pins and nothing else | Style and coverage drift go unenforced | Engineering | Backlog |
| Both guides under-state the seed's added precondition causes and the datastore test's manifest-fault branches; three mechanism divergences await a specification update; five `psql` client variable names sit outside the manifest | A reader can meet an undocumented exit code; specification text and code differ in mechanism only | Engineering | Backlog |

## 1.5 Access Issues

| System/Resource | Type of Access | Issue Description | Resolution Status | Owner |
|---|---|---|---|---|
| PostgreSQL 18.7 cluster (127.0.0.1:5432) | Database credential | The supplied database password does not match the digest recorded in the environment's setup instructions, although it authenticates successfully and every datastore check passes with it | Open — the value works but the record is stale, so a rotation check comparing against it will report a mismatch | Environment owner |
| Environment files folder | TLS client key | The instructions' conditional check for `client.key` does not apply: the folder is absent, so no key validation was needed | Closed — not applicable | Environment owner |
| TCP port 3000 | Host-wide port | Not an access grant but a shared resource: the literal port is host-global, so one instance serves at a time and the suite serialises on it | Managed — the suite takes a private advisory claim and skips, naming the port, if another process holds it | Engineering |

## 1.6 Recommended Next Steps

1. [High] Decide the header-block byte bound, then implement it or record the exception (6h).
2. [High] Cover the five guarded branches; re-run the process suite on Windows (10h).
3. [Medium] Restore bounded diagnostics for serving-layer faults (5h).
4. [Medium] Set the seed's whitespace-credential policy and decide the trigger question (4h).
5. [Low] Align both guides and the specification with the delivered mechanisms (3h).

# 2. Project Hours Breakdown

## 2.1 Completed Work Detail

| Component | Hours | Description |
|---|---|---|
| Response pipeline (`app.py:49-131`) | 16 | Module constants, the `before_request` answer that returns before routing, and the `after_request` shaping that sets `Content-Length: 14`, removes `Content-Type` and, for HEAD, drops the length and disables the framework's automatic length. Carries contract items P2–P6 and accepted difference 1. |
| Serving layer and lifecycle (`app.py:32-47`, `133-262`) | 20 | `ParityRequestHandler` with the raised header-count ceiling and its `hasattr` guard, the request-line acceptance that answers version-less requests, the `Server`-header drop, the silenced request/error/message logs, the 60-second connection bound and the discarded request-thread traceback; `main()` binds the literals, prints the single startup line after the bind and serves until signalled. Carries P1, P7, P9–P12 and accepted differences 2–4. |
| In-process parity suite (`tests/test_parity.py`) | 12 | 29 cases: a 7-method × 3-path matrix with a full header snapshot per cell, HEAD framing on three paths, response identity, a declared 1 MB body and a chunk-declaring body that fail if read, request-header insensitivity, and the declared idle bound. Expectations are literals, never imports of the application's constants. |
| Process, wire and lifecycle suite (`tests/test_process.py`) | 20 | 23 cases against the real child process: exact startup line and per-request silence, wire header set, HEAD anchoring, HTTP/1.0 framing, non-loopback binding, header-count and per-line ceilings, version-less acceptance across nine shapes, framed refusals, a single `100 Continue` frame, 50-way concurrency, bind conflict, `SIGINT` and `SIGTERM`; plus the private port claim, bounded readiness read and framed socket helpers that make the suite hostable on a shared machine. |
| Configuration manifest (`config/required_env.json`) | 4 | Seven entries with name, purpose, format, secrecy and optionality under a `schema_version` and a named-predicate map; no value field exists in the schema, and the datastore entries stay mandatory so a drift report on an unconfigured host is honest. |
| Configuration drift check (`scripts/check_config.py`) | 10 | Manifest resolved from the repository root, schema and empty-inventory rejection, argument rejection with usage on stderr, three predicates (`non_empty`, `hostname`, `port` implemented without converting the value), one `<NAME>: <verdict>` line per entry, and exit `0` / `1` / `2`. Prints no value, length, window or transform. |
| Datastore connectivity test (`tests/test_db_integration.py`) | 9 | Names derived from the manifest by URL field, URL composed at run time with `URL.create`, one connection, a `SELECT 1` round trip, a 5-second connect timeout, name-only skips for absent or malformed settings, and a driver failure converted to a class-only `AssertionError` raised `from None` so no connection parameter can reach any output channel. |
| Operator seed (`seed.sql`) | 7 | Creates `app_user` if absent, reads the credential through psql's `\getenv`, upserts the admin row from the psql variable, stops before any write when the credential is absent or empty, asserts the destination column is a text type before writing, and runs under `\set VERBOSITY terse` so a server error cannot print the row. |
| Pinned dependency manifests (`requirements.txt`, `requirements-dev.txt`) | 2 | Flask 3.1.3 and Werkzeug 3.1.9 for the runtime; pytest 9.2.0, SQLAlchemy 2.1.10 and psycopg[binary] 3.3.10 for the tests and scripts, pulled in through a single `-r requirements.txt` line. No other package is declared. |
| Run, contract and configuration reference (`README.md`) | 13 | What the service is, both quick starts including the retained Node command and its unmet prerequisite, curl verification, the ready-to-run `Authorization` example, the contract table including the interrupt row, accepted differences 1–4 with the per-line and per-count header ceilings, Configuration Reference Part A and Part B by name, tool usage for the check, the seed and the datastore test, the tests, the layout, and the statement that no configuration value is recorded in the repository. |
| Hindi environment setup guide (`docs/environment-setup.md`) | 10 | Thirteen sections in Hindi: the service, requirements with the 3.11 floor and the validated CPython 3.12.3, interpreter and virtual environment with the Windows spellings, dependency install, run and its expected line, verification requests including HEAD, the configuration check with its exit codes, the optional datastore test, the optional seed step with the `PG*` mapping, the whole suite, troubleshooting, and the disclosure rules — every example value an angle-bracket placeholder. |
| Retained behavioural reference (`server (1).js`) | 1 | Kept byte-identical as the definition of the contract; hash-compared, never imported, spawned or executed by any delivered command. |
| **Total** | **124** | |

## 2.2 Remaining Work Detail

| Category | Hours | Priority |
|---|---|---|
| Path-to-production verification: regression coverage for the five branches that are built but asserted only indirectly — the 60-second idle bound's expiry, the header-cap guard's failure path, the discarded request-error hook, the harness's startup-failure diagnostic and its HEAD stall/late-body branches — and a Windows re-run of the process suite for its four platform-only behaviours | 10 | High |
| Path-to-production security: decide whether the all-interfaces listener needs a per-connection header-block byte bound, then implement it or record the exception; the README's accepted-differences section, the process suite and any request-size policy move with the decision | 6 | High |
| Path-to-production observability: give a serving-layer fault a bounded, operator-visible diagnostic without breaking the single startup line and the per-request silence | 5 | Medium |
| Path-to-production security: a non-empty/whitespace credential policy for the seed, and a decision on a destination trigger that prints the row value in its own message | 4 | Medium |
| Path-to-production documentation: align both guides with the seed's added precondition causes and the datastore test's manifest-fault branches, and fold the three mechanism divergences and the five `psql` client variable names into the specification | 3 | Low |
| **Total** | **28** | |

# 3. Test Results

Every figure below is from a run of this tree on this host, using the documented gate command with the datastore settings exported. No coverage tool is configured or installed, so no coverage percentage is reported for any row.

| Area / Category | Framework | Tests | Passed | Failed | Coverage | What This Proves |
|---|---|---|---|---|---|---|
| HTTP contract, in-process (`tests/test_parity.py`) | pytest 9.2.0 | 29 | 29 | 0 | Not measured | Every non-HEAD method and path answers `200` with the 14-byte body and an identical header snapshot; HEAD carries neither a length nor a body; a 1 MB declared body and a chunk-declaring body are never read. |
| Wire, lifecycle and parser acceptance (`tests/test_process.py`) | pytest 9.2.0 | 23 | 23 | 0 | Not measured | A real child process prints exactly one startup line after the bind and nothing per request; the header set, HEAD framing and HTTP/1.0 framing are correct on the socket; 2,000 header lines are served and 2,001 refused; nine version-less request shapes are answered and two refused lines get framed pages; 50-way concurrency is identical; a busy port exits `1` silently on stdout; `SIGINT` exits `0` and `SIGTERM` ends by the signal, both releasing the port. |
| Datastore connectivity (`tests/test_db_integration.py`) | pytest 9.2.0 + SQLAlchemy 2.1.10 / psycopg 3.3.10 | 2 | 2 | 0 | Not measured | The connection URL is composed at run time from the manifest's five datastore names and a real `SELECT 1` round trip succeeds against PostgreSQL 18.7; a driver failure reports only its error class, with the driver's own message withheld. |
| Whole-package gate, datastore configured | pytest 9.2.0 | 54 | 54 | 0 | Not measured | The three modules together pass with no skips, so the suite's datastore path executes rather than skipping. |
| Whole-package gate, datastore settings absent | pytest 9.2.0 | 54 | 53 | 0 | 1 skipped | The datastore test skips rather than failing, and its reason names only the four absent variables — never a value. |
| Whole-package gate on a fresh virtualenv | pytest 9.2.0 | 54 | 54 | 0 | Not measured | The five pins install from the two requirement files and the entire contract holds on CPython 3.13.18 as well as on the validated 3.12.3. |

**Not Covered**

- `scripts/check_config.py` has no automated test. Its verdicts, exit codes `0`/`1`/`2`, schema rejections and CWD independence are exercised only by running it, which the development guide and the runtime section record.
- `seed.sql` has no automated test and is never invoked by the application or the suite. Its create, re-apply, absent-credential and empty-credential paths are exercised only by running it against a server.
- The 60-second idle bound: the suite asserts the declared bound, not an expiry; a silent connection and a half-sent one were closed at about 60 seconds when driven directly.
- The header-cap guard's failure branch (an interpreter that renames `http.client._MAXHEADERS`) raises by design and is reached only by deleting the attribute in a fresh interpreter.
- The discarded request-thread error hook: reached only by a synthetic fault outside the request pipeline, never by an application-level error.
- The test harness's own failure paths: a child that never prints a startup line, a HEAD reply that stalls, and a HEAD reply that carries a body after the grace window.
- Every Windows-only branch: the `SIGTERM` exit-status branch, the `SIGINT` test's skip, the no-`fcntl` fallback in the port claim, and the PowerShell command spellings in both guides. No Windows host was available, so these are unexecuted.
- The real `--http1.0`, `/admin/nested?x=1`, eight-method-loop and `Authorization` command forms exist only in the English README; the Hindi guide teaches the shared subset. Neither document's prose is checked by any test.
- Documentation accuracy in general: no test reads either Markdown file, so a claim about behaviour is only as current as the last person who ran the behaviour.

# 4. Runtime Validation & UI Verification

The service has no user interface: a successful reply carries no `Content-Type`, no HTML and no assets, so every fact below was observed on a socket, in the process's streams, or in the database. All runs were serialised on the literal port 3000, and only the process a run started was signalled.

- ✅ Operational — Startup and readiness: exactly one stdout line `Server running at http://127.0.0.1:3000/`, printed after the socket binds, with nothing further on either stream across every request issued.
- ✅ Operational — Reply contract: `GET` on a nested path returns `HTTP/1.1 200 OK` with `Date`, `Content-Length: 14` and `Connection: close`, the 14-byte body `Hello, World!\n`, and no `Content-Type`, `Server`, `Keep-Alive` or duplicate `Connection`.
- ✅ Operational — HEAD framing: `200` with `Date` and `Connection: close` only, no `Content-Length`, no `Transfer-Encoding`, zero body bytes.
- ✅ Operational — Methods and paths: eight methods on arbitrary paths all answer `200` with the same bytes; `OPTIONS` carries the body and no `Allow`; no request produces `404` or `405`.
- ✅ Operational — Client framing variations: an HTTP/1.0 request is answered `HTTP/1.1 200 OK` with an explicit length and a close, never chunked; HTTP/0.9-shaped and double-space request lines are answered `200` rather than refused.
- ✅ Operational — Parser limits and refusals: 2,000 header lines served and 2,001 refused with `431 Too many headers`; a 65,536-byte header line served and 65,537 refused with `431 Line too long`; a malformed request line produces a framed `400` page and an over-long request line a framed `414` — never a bare body.
- ✅ Operational — `Expect: 100-continue` and concurrency: exactly one interim frame before the single `200`, and 200 requests at 50-way concurrency return identical replies.
- ✅ Operational — Lifecycle: a second instance on the busy port exits `1` with zero stdout bytes and an `Address already in use` diagnostic while the first keeps serving; `SIGINT` exits `0` with both streams empty; `SIGTERM` ends the process by the signal with no shutdown line and releases the port.
- ✅ Operational — Datastore integration: a `SELECT 1` round trip against PostgreSQL 18.7 with the URL composed at run time, and the operator seed applied to a live database — one `admin` row, idempotent on re-apply, exit `3` with nothing written when the credential is unset.
- ✅ Operational — Configuration drift check: seven verdict lines, exit `1` with the datastore names absent on this host, exit `0` with them set, and exit `2` with usage on stderr for any argument including `--help`.

**Not exercised at runtime**

- Windows behaviour of any kind: the `SIGTERM` exit-status branch, the `SIGINT` test's skip, the no-`fcntl` fallback and the PowerShell spellings were never run.
- A serving-layer fault under production conditions: the hook that discards a request-thread traceback has been driven only by a synthetic fault, so its real-world silence is unconfirmed.
- The interpreter-rename path of the header-cap guard: the failure branch was reached only by deleting the private attribute in a fresh interpreter.
- A destination schema carrying a trigger that prints the row, and a credential that is set but whitespace-only, were never applied to the seed.
- No browser, screenshot or screen recording exists for any flow, because the service renders nothing.

# 5. Compliance & Quality Review

## 5.1 Compliance Matrix

| Deliverable | Benchmark | Status | Evidence | Progress |
|---|---|---|---|---|
| HTTP response contract (P2–P6, P8) | Every method and path answered identically; header set and its absences preserved | Pass | `tests/test_parity.py` (29 cases), `tests/test_process.py` (23 cases), wire probes | ✅ Complete |
| Serving lifecycle (P1, P9–P12) | One readiness line after the bind, silence per request, exit behaviour on conflict and signals | Pass | `tests/test_process.py` lifecycle cases; direct `SIGINT`/`SIGTERM`/bind-conflict runs | ✅ Complete |
| Accepted differences 1–4 | Every framework-induced difference recorded and honoured rather than hidden | Pass | `README.md` accepted-differences section; no keep-alive header on the wire; explicit length on 1.0 replies | ✅ Complete |
| Parser acceptance | Never refuse a request the original served; refusals always framed | Pass | 2,000/2,001 header lines, 65,536/65,537-byte lines, nine version-less shapes, framed 400/414/431 pages | ✅ Complete |
| Secret-free artefacts | Names, purposes and formats only — no value, transform, length or fragment | Pass | Manifest schema has no value field; check prints three-state verdicts; datastore failure text names only the error class; seed uses `\getenv` | ✅ Complete |
| Single configuration inventory | One manifest consumed by the check and the datastore test, resolved from the repository root | Pass | `config/required_env.json`; both consumers derive names from it; `psql` client names documented but outside it (§5.2) | ✅ Complete |
| Dependency pinning | Exact versions only, no floating ranges | Pass | Two requirement files with five exact pins; a fresh virtualenv resolves exactly those five | ✅ Complete |
| Contract test coverage | Each contract item asserted rather than assumed | Pass | 54 cases across three modules; literal expectations, never imports of application constants | ✅ Complete |
| Paired documentation | Same commands in both languages; every example value a placeholder | Pass | README and Hindi guide share byte-identical command lines; angle-bracket placeholders only | ✅ Complete |
| Retained behavioural reference | Source kept byte-identical, never executed by the delivered suite | Pass | `server (1).js` blob identical to the base commit; no command imports or spawns it | ✅ Complete |
| Scope discipline | No capability the original lacked: no routing, auth, persistence, security headers, health endpoint or port override | Pass | `app.py` reads no environment variable, declares no route, opens no connection | ✅ Complete |
| Error-output confinement | No credential or caller-supplied text on any output channel | Pass | Logs and request-thread tracebacks silenced; seed runs under `VERBOSITY terse`; error pages escape the request line | ✅ Complete |

## 5.2 AAP & Rule Divergences and Gaps

No user-specified rules were supplied for this project, so every divergence below is measured against the Agent Action Plan. None blocks release; the three that need a human decision are the ones recorded in §1.4 and costed in §2.2 under the documentation-alignment item.

| # | What the AAP/Rule Required | What Was Delivered Instead | Why It Diverged | Impact | Remediation |
|---|---|---|---|---|---|
| 1 | §0.8.1: `Flask(__name__)` with no routes | `Flask(__name__, static_folder=None)` (`app.py:64`) | Makes "no route is declared" a property of the construction rather than of the hook answering first (§0.4.2 P6) | None observable — no request reaches routing | Record in the specification |
| 2 | §0.4.2 P11 mechanism: "No signal handler is installed; `serve_forever` runs inside `try/except KeyboardInterrupt`" | A `SIGINT`-only handler raising `SystemExit(0)`, registered under the entrypoint guard, plus an import-time `KeyboardInterrupt` guard (`app.py:32-47`) | The same row's requirement and accepted difference 4 — interrupt exits `0` with no output — cannot hold from the first byte of the module without it; `SIGTERM` still has no handler and still dies by the signal | None; importers keep their own disposition | Record in the specification; no code change |
| 3 | §0.4.2 P9 mechanism: "`werkzeug` logger set to ERROR and `log_request` a no-op" | Those, plus `log_error`/`log_message` no-ops, a `NullHandler` on the werkzeug logger and a no-op request-thread error hook (`app.py:184-228`) | §0.7.5 requires a differing serving-layer default to be neutralised in code; the named mechanisms do not reach framework-level failures | Fully silent stderr means a serving-layer fault leaves no in-process trace (an open item) | Bounded diagnostics, costed at 5h |
| 4 | §0.4.3 accepted difference 2: a malformed request line is rendered as the serving layer's error page, and parser rejections are described as not emulated | A request line that names no version is completed to the version the parser assumes and answered `200`; only unreadable lines are refused, and always as framed pages (`app.py:164-199`) | Accepted difference 2's own governing invariant — the port may accept a superset but may not refuse a request the original served; the original runtime served version-less lines | The README's example understates what the served code accepts | Update the accepted-difference wording in the specification and the README |
| 5 | §0.3.1: the datastore test carries a literal `SETTINGS` tuple | Names derived from `config/required_env.json` by URL field (`tests/test_db_integration.py:48-152`) | §0.7.4 and §0.8.2 make the manifest the single inventory; the normative rows outrank the plan's illustration | A manifest rename moves both consumers together; a manifest fault skips rather than failing collection | Record in the specification |
| 6 | §0.8.1: `seed.sql` creates the table, reads `\getenv`, inserts the row | The same three, plus absent/empty guards, a value-free text-type precondition on the destination column and `\set VERBOSITY terse` (`seed.sql:20-83`) | §0.5.1/§0.5.3 forbid a credential on any output channel; a mistyped destination schema could otherwise print the failing row | Blocks the cast- and constraint-echo paths; a destination trigger that prints the row is still unguarded | Credential-policy decision, costed at 4h |
| 7 | §0.10.7 rationale: `\getenv` is "the only route where the value never reaches the file, the command line or the process table" | Both guides state the narrower truth: off the command line and its argument list, but readable from the process environment and written to shell history when typed (`README.md:203`, `docs/environment-setup.md:254`) | The absolute claim is false for the mechanism the plan mandates, which reads an exported variable | Operators see the real exposure and are told to unset | None; the deliverable is accurate |
| 8 | §0.6.1: four units in order — constants, `before_request`, `after_request`, handler + `main()` | The four units in order, plus a short prologue (import guard, interrupt hook, entrypoint registration), a module-level request-error hook between the class and `main()`, the parser-ceiling assignment and the handled connection bound | These mechanisms must run before the framework import and before any request is parsed; all sit inside existing units, and no module, package or settings object was added | None; no new file, no configuration surface | Record in the specification |
| 9 | §0.7.4: the manifest is the single inventory of configuration names | Both guides document `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE` and `PGPASSWORD` for `psql` without manifest entries | They are psql's own client interface, on the same footing as `ON_ERROR_STOP`, and the plan's seed already depends on psql's environment | A reader may expect them in the manifest; nothing checks them | Decide whether to add them to the manifest or to state the exclusion |
| 10 | §0.4.4: "a declared 1 MB POST and a chunked POST" | The in-process case declares `Transfer-Encoding: chunked` and asserts the body is never read; chunk framing itself is exercised in the process suite | In process there is no de-chunking layer — the serving layer decodes chunk framing before the application is invoked — so a chunk-framed WSGI input would be indistinguishable from any other body | The observable contract (200, 14 bytes, unread body) is asserted in both layers | None |
| 11 | §0.12.2: the interpreter is recorded as the host's CPython 3.12.3 with its paths | Both documents state "3.11 or newer, validated on CPython 3.12.3" and name no host path | One machine's layout is not project documentation; the requirement is reproducible elsewhere | A reader supplies their own interpreter; a fresh virtualenv on 3.13.18 passes the same suite | None |

**Divergence 2 in detail.** The instinct to record a signal handler as "extra behaviour" does not survive contact with the contract: accepted difference 4 promises that an interrupt exits `0` and prints nothing, and a `try/except` around the serving loop can honour that only once the loop is reached, which is after the framework import. The handler is therefore registered under `if __name__ == "__main__":` before the module's own imports complete, so an import by a test leaves the importer's disposition untouched, and `SIGTERM` is left with no handler at all — it still dies by the signal, as the contract requires (`app.py:32-47`). The behaviour the specification asks for and the behaviour the code produces are identical; only the mechanism cell differs. A human should update that cell when the specification is next revised, which the 3-hour documentation-alignment item in §2.2 covers.

**Divergence 4 in detail.** Accepted difference 2 records that parser-level rejections are not emulated and that a malformed request line is rendered as the serving layer's error page. Measurement of the retained runtime showed that a request line carrying no version — `GET /` with no `HTTP/x.y` — was *served* by the original, so refusing it with an error page would have broken the invariant the same accepted difference states: the port may accept more than the source did, but it may not refuse something the source served. The handler completes such a line to the version the parser would assume before parsing it, and raises any parsed version below `HTTP/1.0` to its own, so the reply keeps its status line and framing headers (`app.py:164-199`). Genuinely unreadable lines — a single token, an unreadable version token — are still refused, and always as framed pages. Nine served shapes and two refused lines are pinned in `tests/test_process.py`. Only the documentation example needs the human decision.

**Divergence 9 in detail.** The specification makes the manifest the one inventory of configuration names, and the guides nonetheless teach five `psql` client variables that the manifest does not declare. They are not this project's configuration: they are libpq's own interface, and the seed the plan prescribes already depends on psql's environment to carry the credential, which is why documenting them is what makes the seed step runnable on a host whose connection defaults point elsewhere. The awkwardness is real — a reader comparing the two documents will find names in one and not the other. The decision is whether to declare them in the manifest as a separate, non-application group or to state the exclusion in the manifest's own description; either closes the gap without touching code. Both documents agree on the values only as angle-bracket placeholders, so no disclosure is involved.

# 6. Risk Assessment

| Risk | Category | Severity | Probability | Mitigation | Status |
|---|---|---|---|---|---|
| The service raises `http.client._MAXHEADERS` at import and refuses to start if a future interpreter renames that private attribute, so a Python upgrade can fail before the socket binds | Technical | Medium | Medium | The guard's message names the cause; the pin set and interpreter are documented; any interpreter upgrade must re-run the process suite, which fails loudly | Open |
| No per-connection header-block byte bound: a client may send up to 2,000 header lines of up to 65,536 bytes each on a listener bound to all interfaces | Security | Medium | Low to Medium | The 2,000-line cap bounds the count; a byte bound is the open hardening item (6h) | Open |
| Access log, error log and request-thread tracebacks are all suppressed, so a framework-level fault leaves no in-process diagnostic | Operational | Medium | Low | The bind-conflict diagnostic still reaches stderr; exit status and the single startup line are observable; a bounded diagnostic is the open item (5h) | Open |
| The datastore test skips when its five settings are absent, so a pipeline run without a datastore proves nothing about that path | Integration | Medium | High | The skip names the absent variables; the deployment pipeline must export them (zero-hour configuration task) | Open |
| A destination schema's own trigger can print the seeded row value in a primary message, and a whitespace-only credential is accepted | Security | Low | Low | `VERBOSITY terse` confines server errors to primary fields; the absent/empty guards stop the common case; a policy decision is the open item (4h) | Open |
| The process suite serialises on the literal port 3000 through an advisory claim, so a squatted or contended claim costs exclusion and the suite then skips after its bounded wait | Operational | Low | Medium | The claim lives in a per-user directory created at `0700` and is opened `O_NOFOLLOW`; the skip names only the port | Open |
| No coverage tool, linter or CI configuration exists, so style and coverage drift go unenforced | Technical | Low | High | The suite itself is the gate; the Python files meet pycodestyle's defaults | Open |
| The 60-second idle bound is stricter than the original runtime's 300-second request timeout for a slowly-sent body | Integration | Low | Low | The reply is written before the post-response drain, so an ordinary client still receives its answer | Accepted |

# 7. Visual Project Status

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'pie1': '#5B39F3', 'pie2': '#FFFFFF', 'pieStrokeColor': '#B23AF2', 'pieOuterStrokeColor': '#B23AF2'}}}%%
pie title Project Hours Breakdown
    "Completed Work (124h)" : 124
    "Remaining Work (28h)" : 28
```

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'pie1': '#5B39F3', 'pie2': '#FFFFFF', 'pieStrokeColor': '#B23AF2', 'pieOuterStrokeColor': '#B23AF2'}}}%%
pie title Remaining Work by Category
    "Verification coverage (10h)" : 10
    "Listener byte bound (6h)" : 6
    "Fault diagnostics (5h)" : 5
    "Seed credential policy (4h)" : 4
    "Documentation alignment (3h)" : 3
```

| Remaining category | Hours | Priority |
|---|---|---|
| Verification coverage for guarded branches, and a Windows re-run | 10 | High |
| Per-connection header-block byte bound | 6 | High |
| Diagnostics for serving-layer faults | 5 | Medium |
| Seed credential policy | 4 | Medium |
| Documentation and specification alignment | 3 | Low |
| **Total** | **28** | |

# 8. Summary & Recommendations

The port is functionally complete and verified at 82% of the hours this specification scopes: 124 hours delivered against 28 hours of production hardening that remain. Forty-seven of the forty-eight requirements are done. The one that is not — the value-level half of the configuration-drift request, where reversed and hexadecimal records of each secret were asked for — is refused by design rather than left unfinished: such a record is the secret in another encoding, and the delivered substitute answers the question the request was really asking ("is this name configured, and is it well formed?") with a three-state verdict that discloses nothing. Everything the original Node.js listener did, the Python application now does byte for byte: the same status, the same fourteen bytes, the same headers and the same absences, the same HEAD framing, the same single readiness line, the same exit behaviour on a busy port and on a signal.

What was exercised to prove it is the substance of this handover. Three test modules, 54 cases, all passing with the datastore configured and 53 passing with one documented skip when it is not: 29 in-process cases that assert the contract against literal expectations, 23 process-level cases that spawn the real entrypoint and read the socket, and 2 datastore cases that round-trip through live PostgreSQL 18.7. Above the suite, the contract was driven by hand at every boundary that matters — the header-count ceiling at 2,000 and 2,001 lines, the per-line ceiling at 65,536 and 65,537 bytes, nine version-less request shapes, framed refusals, an HTTP/1.0 client, fifty-way concurrency, a second instance losing the port, and both signals. Four framework-induced differences from the original runtime are recorded in the README rather than hidden, and the one that would change a client's behaviour — the serving layer closing every connection — is the truthful one: a client reconnects instead of waiting on a socket the server will not reuse.

The gaps that remain are production gaps, not feature gaps, and each is costed in §2.2 and §7. The most consequential is the absent header-block byte bound: the count ceiling bounds how many header lines a client may send, but not how large the block may become, so a hostile client can make the listener buffer up to roughly 128 MB before refusal. Next is diagnosability: the output contract requires silence, and silence was achieved thoroughly enough that a framework-level fault now leaves no in-process trace, which is right for parity and wrong for operations. Third is a small set of branches that are built but only indirectly asserted — the idle bound's expiry among them — plus the four Windows-only behaviours that no host in this environment could execute. The seed's credential path is sound for every schema the specification defines, with two residuals: a whitespace-only credential is accepted, and a destination trigger that prints the row would defeat the verbosity setting.

The path to production is therefore short and concrete: decide the byte bound, restore bounded diagnostics, close the five-branch coverage gap, settle the seed credential policy, and align both guides and the specification with what the code now does. That is 28 hours, and none of it touches the contract. Success looks like this: the same 54 cases passing in a pipeline that exports the datastore settings, a hostile-connection test that cannot exhaust memory, a framework fault that leaves one diagnosable line, and a guide whose every statement matches a behaviour someone re-ran. On that basis the recommendation is to ship the port — it answers exactly as the original did, and its remaining work is hardening around a contract that is already proven — while scheduling the five items above as the first sprint after release.

# 9. Development Guide

## Prerequisites

- CPython 3.11 or newer. The pins were validated on CPython 3.12.3, and the full suite also passes on 3.13.18; check what you have with `python3 --version`.
- TCP port 3000 free. The application binds the literal port on all interfaces and takes no override, so only one instance can serve at a time.
- A PostgreSQL server and a `psql` client of version 15 or newer, only if you intend to run the datastore test or the seed. `\getenv`, which the seed uses, first shipped in PostgreSQL 15.
- No build step: the project is pure Python with no compiler, bundler or make target.

## Environment setup

```bash
cd <your-checkout>
python3 -m venv .venv
source .venv/bin/activate          # PowerShell: .venv\Scripts\Activate.ps1
python --version
```

The checkout has no `.gitignore`, so never commit `.venv/`, `__pycache__/` or `.pytest_cache/`, and avoid `git add -A`. Read `git status` before adding files.

## Dependency installation

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

This resolves exactly five packages: Flask 3.1.3 and Werkzeug 3.1.9 for the runtime, then pytest 9.2.0, SQLAlchemy 2.1.10 and psycopg[binary] 3.3.10 for the tests and scripts. `requirements-dev.txt` pulls the runtime pins through a single `-r requirements.txt` line, so there is one place to change a version. Confirm with `pip list`; anything beyond those five is not part of this project.

## Start the service

```bash
python app.py
```

Expected, and the only output for the whole life of the process:

```
Server running at http://127.0.0.1:3000/
```

The line is printed after the socket binds, so it is a readiness signal: a supervisor that waits for it never marks a dead process healthy. Nothing is printed per request. Stop it with `Ctrl+C`, which exits `0` and prints nothing; `SIGTERM` ends the process by the signal, also silently.

## Verify the contract

In a second shell, with the service running:

```bash
curl -sS -D - http://127.0.0.1:3000/
```

```
HTTP/1.1 200 OK
Date: Thu, 17 Dec 2026 16:10:18 GMT
Content-Length: 14
Connection: close

Hello, World!
```

```bash
curl -sS -I http://127.0.0.1:3000/
curl -sS --http1.0 -D - http://127.0.0.1:3000/
curl -sS -D - -H "Authorization: Bearer $A_API_TOKEN" http://127.0.0.1:3000/
```

The HEAD form prints `Date` and `Connection: close` only — no `Content-Length`, no body. The HTTP/1.0 form prints the same `200`, an explicit `Content-Length: 14` and a close. The `Authorization` form is identical to the plain `GET`: the service inspects no request header, so a `200` says nothing about the token's validity. Any path and any method behave the same way, including `OPTIONS`, which returns the body and no `Allow`.

## Configuration check

```bash
python scripts/check_config.py
```

One line per manifest entry, in manifest order:

```
A_API_TOKEN: present
B_DB_PASSWORD: present
Z_UNUSED_KEY: present
DB_HOST: absent
DB_PORT: absent
DB_USER: absent
DB_NAME: absent
```

Exit `0` when every non-optional entry is present and well formed, `1` on drift (as above, on a host with no datastore configured), `2` when the check cannot run — an unrecognised argument, or a manifest that is missing, unreadable, not JSON, or not shaped as its schema requires. `Z_UNUSED_KEY` is the only optional entry, so its absence alone never fails the run. No value, length or fragment of a value is printed.

## Datastore test

```bash
DB_HOST=127.0.0.1 DB_PORT=5432 DB_USER=appuser DB_NAME=appdb \
  python -m pytest tests/test_db_integration.py
```

Two cases pass against a reachable server; with any of the five settings absent the connectivity case skips and names only the missing variables. The URL is composed at run time from `config/required_env.json`, and a driver failure reports only the driver's error class, because the driver's own message can carry connection parameters.

## Seed the admin row

```bash
psql -f seed.sql
```

The script reads the credential from the environment through `\getenv`, so export it first and point `psql` at the right server — the `DB_*` names are this project's, not libpq's:

```bash
export B_DB_PASSWORD="<B_DB_PASSWORD>"
export PGPASSWORD="$B_DB_PASSWORD"
psql -h <DB_HOST> -p <DB_PORT> -U <DB_USER> -d <DB_NAME> -f seed.sql
unset B_DB_PASSWORD PGPASSWORD
```

It creates `app_user` if absent and upserts the `admin` row; a second run rotates the same single row. It exits `3` before writing anything when the credential is unset or empty. Provisioning is forward-only: there is no rollback, and dropping the table or the row is your decision. The value reaches the server as statement text, so run it with statement logging off, or only against a log you control.

## Run the whole suite

```bash
DB_HOST=127.0.0.1 DB_PORT=5432 DB_USER=appuser DB_NAME=appdb \
  python -m pytest -q
```

54 cases: 29 in-process, 23 process-level, 2 datastore. Without the datastore settings the same command gives 53 passed and 1 skipped. The process module spawns the real application on port 3000, so do not run two suites at once: it takes an advisory claim on the port and, if another process holds the port after its bounded wait, skips its cases with a reason naming the port. A compile-only check, which is the project's whole "build":

```bash
python -W error -m compileall -q app.py scripts/check_config.py tests/*.py
```

Expected: no output, exit `0`.

## Troubleshooting

| Symptom | Cause | Resolution |
|---|---|---|
| `Address already in use`, exit `1`, nothing on stdout | Another process owns port 3000 | Find and stop the other listener, or wait for it; the application never retries |
| The process suite reports skipped cases naming port 3000 | Another run or another server holds the port | Let the other run finish; nothing is wrong with the code |
| `datastore settings not set: DB_HOST, …` | The five settings are not exported in this shell | Export them, or accept the skip when no datastore is configured |
| `check_config` exits `1` with `absent` lines | The named variables are not set in this shell | Export them; on a host with no datastore this exit is the documented outcome |
| `check_config` exits `2` | An argument was passed, or the manifest is missing, unreadable, not JSON or not shaped as its schema requires | Run it with no arguments and confirm `config/required_env.json` parses and keeps `schema_version`, `formats` and `variables` |
| `seed.sql: B_DB_PASSWORD is not set; nothing was created` | The credential is not exported | Export it, then re-run |
| `psql: FATAL: role "<you>" does not exist` | `psql` fell back to its own defaults | Pass `-h`, `-p`, `-U` and `-d`, or export the `PG*` names |
| `psql: error: invalid command \getenv` | The client is older than PostgreSQL 15 | Use a 15-or-newer client |
| `RuntimeError: http.client._MAXHEADERS is missing` at start-up | The interpreter renamed the private header cap | Use a supported interpreter (3.11 or newer, validated on 3.12.3) and re-run the process suite |
| `.venv/` or `__pycache__/` shows up in `git status` | There is no `.gitignore` | Never commit them; direct byte-code outside the tree with `PYTHONPYCACHEPREFIX` if you prefer |
| A second run of the suite times out on the port lock | Another run holds the advisory claim | Wait for it; the claim is per user and lives in a `0700` directory outside the checkout |

# 10. Appendices

## A. Command Reference

| Purpose | Command |
|---|---|
| Create and activate a virtual environment | `python3 -m venv .venv` then `source .venv/bin/activate` |
| Install all pins | `pip install -r requirements.txt -r requirements-dev.txt` |
| Start the service | `python app.py` |
| Verify a normal reply | `curl -sS -D - http://127.0.0.1:3000/` |
| Verify HEAD framing | `curl -sS -I http://127.0.0.1:3000/` |
| Verify an HTTP/1.0 client | `curl -sS --http1.0 -D - http://127.0.0.1:3000/` |
| Verify that request headers are ignored | `curl -sS -D - -H "Authorization: Bearer $A_API_TOKEN" http://127.0.0.1:3000/` |
| Run the configuration drift check | `python scripts/check_config.py` |
| Run the datastore test | `DB_HOST=127.0.0.1 DB_PORT=5432 DB_USER=appuser DB_NAME=appdb python -m pytest tests/test_db_integration.py` |
| Seed the admin row | `psql -h <DB_HOST> -p <DB_PORT> -U <DB_USER> -d <DB_NAME> -f seed.sql` |
| Run the whole suite | `DB_HOST=127.0.0.1 DB_PORT=5432 DB_USER=appuser DB_NAME=appdb python -m pytest -q` |
| Compile check (the project's only "build") | `python -W error -m compileall -q app.py scripts/check_config.py tests/*.py` |
| Run the retained Node original, for comparison only | `node "server (1).js"` — fails until a `lodash` resolves; see the README |

## B. Port Reference

| Port | Protocol | Bound by | Notes |
|---|---|---|---|
| 3000 | HTTP | `app.py` on all interfaces | Literal, with no environment override. One instance per host. The process suite spawns the same entrypoint, so suites must not run concurrently. |

No other port, socket, queue, cache or broker is involved: the project has no message queue, no cache service and no TLS listener.

## C. Key File Locations

| Path | Role |
|---|---|
| `app.py` | The port: constants, the two request hooks, `ParityRequestHandler`, `main()` |
| `requirements.txt`, `requirements-dev.txt` | The five exact pins; the dev file pulls the runtime file |
| `config/required_env.json` | The single inventory of configuration names, purposes and formats |
| `scripts/check_config.py` | Presence-and-format drift check over that manifest |
| `seed.sql` | Operator-run bootstrap for `app_user` and the admin row |
| `tests/test_parity.py` | In-process contract assertions (29 cases) |
| `tests/test_process.py` | Process, wire, parser and lifecycle assertions (23 cases) |
| `tests/test_db_integration.py` | Datastore connectivity and failure-redaction assertions (2 cases) |
| `README.md` | Run, verify, contract table, accepted differences, configuration reference |
| `docs/environment-setup.md` | The same setup and verification in Hindi, placeholders only |
| `server (1).js` | Retained behavioural reference; never imported or executed |

## D. Technology Versions

| Item | Version | Role |
|---|---|---|
| CPython | 3.12.3 validated; 3.11 or newer supported | Runtime for the application, tests and scripts. The full suite also passes on 3.13.18 |
| Flask | 3.1.3 | Application framework: request pipeline, `Response`, test client |
| Werkzeug | 3.1.9 | Serving layer: `make_server`, `WSGIRequestHandler`; owns framing, the `Server` header and connection handling |
| pytest | 9.2.0 | Test runner |
| SQLAlchemy | 2.1.10 | Engine-agnostic connection in the datastore test |
| psycopg[binary] | 3.3.10 | PostgreSQL driver behind the `postgresql+psycopg` URL |
| PostgreSQL | 18.7 verified; 15 or newer required | Datastore for the connectivity test and the seed (`\getenv` ships in 15) |
| curl | Any current release | Manual verification of the replies |
| Node.js | 22.x observed | Only if you choose to run the retained original; no delivered command needs it |

## E. Environment Variable Reference

The application reads no environment variable at all. These names belong to the tooling around it, and no file in the repository records a value, a length or any transform of one.

| Name | Referenced by | Format | Required |
|---|---|---|---|
| `A_API_TOKEN` | README curl example, manifest, check script, Hindi guide | Non-empty string | Yes — shown in the example as `$A_API_TOKEN`, expanded by your shell |
| `B_DB_PASSWORD` | Seed, datastore test, manifest, check script, both guides | Non-empty string | Yes |
| `Z_UNUSED_KEY` | Manifest only, reported by the check script | Non-empty string | No — the only optional entry |
| `DB_HOST` | Datastore test, manifest | Hostname, no whitespace or `://` | Yes |
| `DB_PORT` | Datastore test, manifest | Digits forming an integer 1–65535 | Yes |
| `DB_USER` | Datastore test, manifest | Non-empty string | Yes |
| `DB_NAME` | Datastore test, manifest | Non-empty string | Yes |
| `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, `PGPASSWORD` | Both guides' seed step | `psql`'s own client interface | No — informational, and documented rather than manifested |

## F. Developer Tools Guide

- `pytest -q` runs everything; `pytest -q tests/test_parity.py` runs only the in-process half and needs no port, so it is safe while another instance serves. `pytest -q tests/test_process.py` owns the port for its duration.
- Raise verbosity with `pytest -q -rs` to see skip reasons, which always name variables or the port and never a value.
- `curl -D -` dumps the response headers; `curl -I` sends `HEAD`.
- `psql` is needed only for the seed and for inspecting `app_user`; the tests create nothing.
- No linter, formatter, coverage tool, type checker, CI configuration or container definition is part of this project. The delivered Python meets pycodestyle's default limits; if you add a tool, add it as a new pin and say so in the requirements files.

## G. Glossary

| Term | Meaning here |
|---|---|
| Parity | Byte-identical client-observable behaviour with the retained Node.js original |
| Accepted difference | A framework-induced difference from the original, recorded in the README instead of being hidden or emulated |
| Parser acceptance | Which requests the serving layer admits at all; decided below the application, so it is recorded rather than coded |
| Framed reply | A reply carrying a status line and framing headers — what every refusal in this service produces, never a bare body |
| Readiness line | The single stdout line printed after the socket binds; the only output the process ever produces |
| Manifest | `config/required_env.json`: names, purposes, formats and the optional flag, with no value field |
| Verdict | One of `present`, `absent` or `malformed` — the only three states the drift check can report |
| Value-free | Computed without reading, counting or transforming a configuration value; the constraint every tool here obeys |
