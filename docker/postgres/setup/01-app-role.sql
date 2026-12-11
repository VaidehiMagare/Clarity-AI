
BEGIN;

-- Create a restricted role for the FastAPI application.
CREATE ROLE ragapp
    NOLOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOINHERIT
    NOREPLICATION
    NOBYPASSRLS;

-- Allow access to the ClarityAI database.
GRANT CONNECT ON DATABASE ragdb TO ragapp;

-- Allow access to permitted objects in the public schema.
GRANT USAGE ON SCHEMA public TO ragapp;

COMMIT;
