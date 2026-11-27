-- Creates the EPS application role and its three databases.
-- Runs automatically in the `db` container (docker-entrypoint-initdb.d) and can be run
-- manually against a native PostgreSQL as a superuser.
-- Local development credentials only; never reuse outside a local machine.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'eps') THEN
        CREATE ROLE eps LOGIN PASSWORD 'eps';
    END IF;
END
$$;

SELECT 'CREATE DATABASE eps OWNER eps'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'eps')\gexec

SELECT 'CREATE DATABASE eps_test OWNER eps'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'eps_test')\gexec

SELECT 'CREATE DATABASE eps_mock OWNER eps'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'eps_mock')\gexec

SELECT 'CREATE DATABASE eps_mock_test OWNER eps'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'eps_mock_test')\gexec
