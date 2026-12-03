#!/bin/bash
# Загрузка источника из архива /seed/$SEED_ARCHIVE. В архиве:
#   ddl.sql     - схема, ключи и ограничения;
#   tables.txt  - порядок загрузки, сначала родители;
#   csv/<таблица>.csv - данные с заголовком, колонки берутся из заголовка.
# Ошибки здесь не фатальны: итог проверяет check.sh по числу строк и FK.
echo "$POSTGRES_DB: загрузка CSV из ${SEED_ARCHIVE:?}"
work="$(mktemp -d)"
tar -xzf "${SEED:-/seed}/$SEED_ARCHIVE" -C "$work"
p() { psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"; }
p -f "$work/ddl.sql"
while read -r t; do
  [ -n "$t" ] || continue
  cols="$(head -1 "$work/csv/$t.csv" | tr -d '\r')"
  p -c "\copy ${SEED_SCHEMA:?}.$t ($cols) FROM '$work/csv/$t.csv' WITH (FORMAT csv, HEADER true)"
done < "$work/tables.txt"
# identity продолжает нумерацию после загруженных ключей
p -o /dev/null -v schema="$SEED_SCHEMA" <<'SQL'
SELECT format('SELECT setval(pg_get_serial_sequence(%L, %L), coalesce(max(%I), 0) + 1, false) FROM %I.%I',
              format('%I.%I', table_schema, table_name), column_name, column_name, table_schema, table_name)
FROM information_schema.columns WHERE is_identity = 'YES' \gexec
SELECT format('ANALYZE %I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname = :'schema' \gexec
SQL
rm -rf "$work"
