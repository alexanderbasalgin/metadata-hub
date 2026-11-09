#!/bin/bash
# Роль чтения для SELECT и information_schema, роль записи добавляет INSERT.
psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v ro="$RO_ROLE" -v rw="$RW_ROLE" -v rop="$RO_PASSWORD" -v rwp="$RW_PASSWORD" <<'SQL'
CREATE ROLE :"ro" LOGIN PASSWORD :'rop' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE :"rw" LOGIN PASSWORD :'rwp' NOSUPERUSER NOCREATEDB NOCREATEROLE IN ROLE :"ro";
SELECT format('GRANT USAGE ON SCHEMA %1$I TO %2$I; GRANT SELECT ON ALL TABLES IN SCHEMA %1$I TO %2$I;', nspname, :'ro')
FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' \gexec
SELECT format('GRANT INSERT ON ALL TABLES IN SCHEMA %1$I TO %2$I; GRANT USAGE ON ALL SEQUENCES IN SCHEMA %1$I TO %2$I;', nspname, :'rw')
FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' \gexec
SQL
