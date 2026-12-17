-- seed.sql — operator-run bootstrap. Creates app_user if absent and inserts or
-- rotates the single admin row. The password is read from the environment by
-- name at run time; no value is stored in this file.
--
-- Operator-run only: the application and the test suite never invoke, import
-- or depend on this script.
-- Prerequisite: a psql client recent enough to support \getenv (PostgreSQL 14
-- or newer), with B_DB_PASSWORD exported in the shell that runs psql.
-- Usage:  psql "$DATABASE_URL" -f seed.sql

\set ON_ERROR_STOP on
\getenv admin_password B_DB_PASSWORD

CREATE TABLE IF NOT EXISTS app_user (
    username text PRIMARY KEY,
    password text NOT NULL
);

INSERT INTO app_user (username, password)
VALUES ('admin', :'admin_password')
ON CONFLICT (username) DO UPDATE SET password = EXCLUDED.password;
