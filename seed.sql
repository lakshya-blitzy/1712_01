-- seed.sql — operator-run bootstrap. Creates app_user if absent and inserts or
-- rotates the single admin row. The password is read from the environment by
-- name at run time; no value is stored in this file. It must not arrive as a
-- psql -v argument or as a shell literal: both leave it in the shell history
-- and in the process argument list. \getenv keeps it out of the file, the
-- command line and the process argument list, but not out of the process
-- environment: the export it reads is typed into the shell, so the value also
-- lands in the shell's history file (README.md, docs/environment-setup.md).
--
-- Operator-run only: the application and the test suite never invoke, import
-- or depend on this script.
-- Prerequisite: a psql client recent enough to support \getenv (PostgreSQL 15
-- or newer), with B_DB_PASSWORD exported in the shell that runs psql.
-- Usage:  psql -f seed.sql
-- Connection: psql's own defaults, the PG* environment variables or ~/.pgpass.
-- Forward-only: this script has no rollback; dropping app_user or the admin row
-- is an operator decision made outside this file.

\set ON_ERROR_STOP on
-- psql's default verbosity appends a server error's DETAIL, HINT and CONTEXT,
-- and PostgreSQL reports the failing row in DETAIL. A pre-existing
-- app_user.password carrying a CHECK constraint or a unique index would
-- therefore print the credential there. terse prints the primary fields only;
-- the primary message still names the failing constraint.
\set VERBOSITY terse
\getenv admin_password B_DB_PASSWORD

-- config/required_env.json declares B_DB_PASSWORD non_empty, so an undefined or
-- empty value stops here, non-zero, before anything is created or rotated.
\if :{?admin_password}
\else
DO $$
BEGIN
    RAISE EXCEPTION 'seed.sql: B_DB_PASSWORD is not set; nothing was created';
END
$$;
\endif
SELECT :'admin_password' = '' AS admin_password_is_empty \gset
\if :admin_password_is_empty
DO $$
BEGIN
    RAISE EXCEPTION 'seed.sql: B_DB_PASSWORD is empty; nothing was created';
END
$$;
\endif

CREATE TABLE IF NOT EXISTS app_user (
    username text PRIMARY KEY,
    password text NOT NULL
);

-- CREATE TABLE IF NOT EXISTS leaves a pre-existing app_user untouched, so the
-- destination column below may belong to a schema this script did not write. A
-- non-string destination makes PostgreSQL quote the value it cannot cast; a
-- string one at worst reports the length the value overruns, which quotes
-- nothing. Assert the type family before the INSERT so the abort is value-free.
DO $$
DECLARE
    destination_type text;
    destination_is_text_family boolean;
BEGIN
    SELECT format_type(a.atttypid, a.atttypmod), t.typcategory = 'S'
      INTO destination_type, destination_is_text_family
      FROM pg_attribute a
      JOIN pg_type t ON t.oid = a.atttypid
     WHERE a.attrelid = 'app_user'::regclass
       AND a.attname = 'password'
       AND a.attnum > 0
       AND NOT a.attisdropped;

    IF destination_type IS NULL THEN
        RAISE EXCEPTION
            'seed.sql: app_user.password is missing; '
            'nothing was created or rotated';
    END IF;
    IF NOT destination_is_text_family THEN
        RAISE EXCEPTION
            'seed.sql: app_user.password must be a text column, found %; '
            'nothing was created or rotated',
            destination_type;
    END IF;
END
$$;

INSERT INTO app_user (username, password)
VALUES ('admin', :'admin_password')
ON CONFLICT (username) DO UPDATE SET password = EXCLUDED.password;
