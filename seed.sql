-- seed.sql — operator-run bootstrap. Creates app_user if absent and inserts or
-- rotates the single admin row. The password is read from the environment by
-- name at run time; no value is stored in this file.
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

INSERT INTO app_user (username, password)
VALUES ('admin', :'admin_password')
ON CONFLICT (username) DO UPDATE SET password = EXCLUDED.password;
