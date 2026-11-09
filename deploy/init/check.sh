#!/bin/bash
# Загрузка считается успешной, только если совпали строки и FK. Метка .seed_ok нужна healthcheck.
if [ -n "${EXPECTED_ROWS:-}" ]; then
  q() { psql -qtA -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"; }
  rows="$(q "SELECT coalesce(sum((xpath('/row/c/text()', query_to_xml(format('SELECT count(*) c FROM %I.%I', schemaname, tablename), false, true, '')))[1]::text::bigint), 0) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema')")"
  fks="$(q "SELECT count(*) FROM pg_constraint WHERE contype = 'f'")"
  echo "проверка $POSTGRES_DB: строк $rows из $EXPECTED_ROWS, FK $fks из $EXPECTED_FK"
  if [ "$rows" != "$EXPECTED_ROWS" ] || [ "$fks" != "$EXPECTED_FK" ]; then
    echo "ОШИБКА: загрузка $POSTGRES_DB неполная" >&2
    exit 1
  fi
fi
touch "${PGDATA:?}/.seed_ok"
