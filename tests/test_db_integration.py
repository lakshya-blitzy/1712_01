"""Datastore integration test: the configured credential reaches PostgreSQL.

This module proves the connectivity and credential path — settings taken from
the environment, a connection URL composed at run time, one connection, and a
``SELECT 1`` round trip — so the repository records no host, port, user,
database name or password, and the test runs wherever the environment is
configured. The variable names it reads are not restated here: they are the
entries of ``config/required_env.json``, the single component that carries
that inventory, chosen by the URL field each one supplies. When a setting is
absent or malformed the test skips, naming the variables at fault without
quoting a value, so the connection URL stays out of this file; its shape, the
only form documented here, is
``postgresql+psycopg://<DB_USER>:<B_DB_PASSWORD>@<DB_HOST>:<DB_PORT>/<DB_NAME>``.

The application itself has no data path: the Node original imported no driver,
constructed no connection and issued no query, so nothing here asserts
application behaviour and nothing here imports the application.
"""

import json
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# Resolved from this module's own location, as scripts/check_config.py does, so
# the manifest is found whatever directory the run starts in.
REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "config" / "required_env.json"

# Seconds to wait for the connection handshake. Without it an unreachable or
# black-holed host holds the run for the OS TCP timeout, and because this suite
# serialises on one literal port that stall delays every later test. psycopg
# hands the value to libpq natively, so no extra dependency is involved.
CONNECT_TIMEOUT_SECONDS = 5

# The connection-URL field each manifest entry supplies, keyed by the role word
# its name ends with: an entry named for the host supplies ``host``, one named
# for the port ``port``, and so on. A name whose last underscore-separated
# segment is exactly the role word is the documented form, and it decides
# whenever another entry also ends in that word; an entry ending in none of
# these words (a token, an unused key) supplies nothing. Ambiguity and absence
# are reported rather than guessed at. The order is the order the fields are
# resolved.
URL_FIELDS = {
    "HOST": "host",
    "PORT": "port",
    "USER": "username",
    "NAME": "database",
    "PASSWORD": "password",
}


def is_port(value: str) -> bool:
    """True when the value satisfies the manifest's ``port`` format.

    Digits only, restricted to ASCII, forming an integer from 1 to 65535. The
    ASCII restriction matters: ``str.isdigit`` accepts Unicode digits that
    ``int`` rejects, so without it a value could pass this guard and still
    raise in the conversion the test body performs. The magnitude is decided
    on the digit string rather than through ``int``, because converting an
    arbitrarily long run of digits raises ``ValueError`` once it passes the
    interpreter's integer-string conversion limit, and a guard that raises is
    a collection error rather than the skip this module promises. Leading
    zeros are dropped, so a zero-padded port still reads as its numeric
    value, and the remaining digits are compared with ``65535`` by length and
    then as strings, which is numeric order for ASCII digits. Only the
    boolean verdict leaves the guard, so no length or fragment of the value
    reaches a skip reason.
    """
    if not (value.isascii() and value.isdigit()):
        return False
    digits = value.lstrip("0")
    if digits == "":
        return False
    limit = "65535"
    if len(digits) != len(limit):
        return len(digits) < len(limit)
    return digits <= limit


def url_field(name: str) -> str | None:
    """Return the role word a manifest variable name ends its segments with."""
    return URL_FIELDS.get(name.rsplit("_", 1)[-1].upper())


def load_settings(path: Path) -> tuple[dict[str, str], str | None]:
    """Return the manifest's URL fields, and why it is unusable if it is.

    The first item maps each URL field to the manifest entry that supplies it;
    the second is ``None`` when that map is complete, or a skip reason naming
    the path and the field or entries at fault. A manifest problem becomes a
    skip reason rather than an exception, because a test that cannot read its
    inventory must not fail collection, and no configuration value is read
    here, so no reason can carry one.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        return {}, f"cannot read manifest {path}: {reason}"
    except UnicodeError as exc:
        return {}, f"manifest {path} is not UTF-8 text: {type(exc).__name__}"
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {}, (
            f"manifest {path} is not valid JSON at line {exc.lineno}, "
            f"column {exc.colno}"
        )
    if not isinstance(document, dict):
        return {}, f"manifest {path} is not a JSON object"
    entries = document.get("variables")
    if not isinstance(entries, list):
        return {}, f"manifest {path} has no 'variables' array"

    names: list[str] = []
    for index, entry in enumerate(entries):
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or name == "":
            return {}, (
                f"manifest {path} has no valid 'name' at variables[{index}]"
            )
        names.append(name)

    settings: dict[str, str] = {}
    for suffix, field in URL_FIELDS.items():
        candidates = [name for name in names if name.upper().endswith(suffix)]
        # A name whose last segment is the role word is the documented form, so
        # it decides when a manifest also carries another name ending in that
        # word.
        documented = [name for name in candidates if url_field(name) == field]
        chosen = documented or candidates
        if len(chosen) > 1:
            return {}, (
                f"manifest {path} names several entries for URL field "
                f"'{field}': " + ", ".join(chosen)
            )
        if not chosen:
            return {}, (
                f"manifest {path} names no entry for URL field '{field}'"
            )
        if chosen[0] in settings.values():
            return {}, (
                f"manifest {path} names {chosen[0]} for two URL fields"
            )
        settings[field] = chosen[0]
    return settings, None


def skip_reason(settings: dict[str, str], problem: str | None) -> str | None:
    """Return why the test cannot run, or ``None`` when it can.

    A manifest problem comes first, because without the manifest no name is
    known. Then each unset name is listed, and last the port setting is held to
    the ``port`` format its manifest entry declares, which is what makes the
    ``int()`` conversion in the test body safe. Every reason carries variable
    names and never a value.
    """
    if problem is not None:
        return problem
    missing = [name for name in settings.values() if not os.environ.get(name)]
    if missing:
        return "datastore settings not set: " + ", ".join(missing)
    port = settings["port"]
    if not is_port(os.environ[port]):
        return "datastore settings malformed: " + port
    return None


SETTINGS, MANIFEST_PROBLEM = load_settings(MANIFEST_PATH)

# Evaluated once, at import, so the marker below carries a constant and a
# manifest problem skips the test instead of breaking collection. The reason is
# spelled ``or ""`` because pytest rejects a boolean condition whose reason is
# not a string, and the reason is unused whenever the condition is false.
SKIP_REASON = skip_reason(SETTINGS, MANIFEST_PROBLEM)


@pytest.mark.skipif(bool(SKIP_REASON), reason=SKIP_REASON or "")
def test_datastore_connectivity():
    """Connect to the configured database and prove the round trip works.

    The URL is built with ``URL.create`` rather than concatenated: measured,
    its ``repr`` and ``str`` render the password as ``***``, so a URL surfaced
    in an assertion failure, a traceback or a log discloses nothing, while a
    hand-built DSN would print the secret in full the first time this test
    failed.
    """
    url = URL.create(
        "postgresql+psycopg",
        username=os.environ[SETTINGS["username"]],
        password=os.environ[SETTINGS["password"]],
        host=os.environ[SETTINGS["host"]],
        # Safe to convert: this body runs only when SKIP_REASON is None, which
        # is the case only once the guard has held this value to the manifest's
        # `port` format, so dropping the leading zeros leaves 1 to 5 ASCII
        # digits. That keeps `int` inside its digit limit even where the
        # setting is a long run of zeros the guard accepts.
        port=int(os.environ[SETTINGS["port"]].lstrip("0")),
        database=os.environ[SETTINGS["database"]],
    )
    engine = create_engine(
        url, connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS}
    )
    try:
        with engine.connect() as connection:
            # The scalar round trip, not the connect call, is what proves the
            # credentials: a connection that opens but cannot execute fails
            # here.
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        # A failing assertion must not leak a pooled connection into the rest
        # of the session.
        engine.dispose()
