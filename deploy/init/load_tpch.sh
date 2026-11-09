#!/bin/bash
echo "tpch: загрузка CSV"
work="$(mktemp -d)"
tar -xzf "${SEED:-/seed}/tpch.tar.gz" -C "$work"
psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$work/ddl.sql"
for t in region nation part supplier partsupp customer orders lineitem; do
  psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "\copy tpch.$t FROM '$work/csv/$t.csv' WITH (FORMAT csv, DELIMITER '|')"
done
rm -rf "$work"
