"""Datastore integration test: the configured credential reaches PostgreSQL.

This module proves the connectivity and credential path — settings taken from
the environment, a connection URL composed at run time, one connection, and a
``SELECT 1`` round trip — so the repository records no host, port, user,
database name or password, and the test runs wherever the environment is
configured. When any of the five settings is unset the test skips, naming the
variables it needs without quoting a value, so the connection URL stays out of
this file; its shape, the only form documented here, is
``postgresql+psycopg://<DB_USER>:<B_DB_PASSWORD>@<DB_HOST>:<DB_PORT>/<DB_NAME>``.

The application itself has no data path: the Node original imported no driver,
constructed no connection and issued no query, so nothing here asserts
application behaviour and nothing here imports the application.
"""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# The names are literals rather than a read of config/required_env.json: this
# module needs exactly the five it composes, and parsing another artefact's
# schema would turn a legitimate skip into a collection error. They are
# byte-identical to that manifest's DB_HOST, DB_PORT, DB_USER, DB_NAME and
# B_DB_PASSWORD entries, and DB_PORT carries its `port` format there (digits
# only, 1-65535), which is what makes the int() conversion below safe once this
# guard has passed.
SETTINGS = ("DB_HOST", "DB_PORT", "DB_USER", "DB_NAME", "B_DB_PASSWORD")


@pytest.mark.skipif(
    any(not os.environ.get(name) for name in SETTINGS),
    reason="datastore settings not set: " + ", ".join(SETTINGS),
)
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
        username=os.environ["DB_USER"],
        password=os.environ["B_DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        database=os.environ["DB_NAME"],
    )
    engine = create_engine(url)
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
