#!/bin/sh
# Runs ONCE, when the production database volume is first initialised (Postgres image
# docker-entrypoint-initdb.d). Creates the least-privilege role the API connects with.
# Table privileges are (re)applied after every migration by scripts/grant_app_role.py.
set -eu

psql -v ON_ERROR_STOP=1 \
  -v app_role="${FUELTRACK_APP_DB_ROLE:-fueltrack_app}" \
  -v app_password="${FUELTRACK_APP_DB_PASSWORD:?set FUELTRACK_APP_DB_PASSWORD}" \
  -v db="$POSTGRES_DB" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE :"app_role" LOGIN PASSWORD :'app_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
GRANT CONNECT ON DATABASE :"db" TO :"app_role";
GRANT USAGE ON SCHEMA public TO :"app_role";
-- Nobody but the owner creates objects in the schema.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
