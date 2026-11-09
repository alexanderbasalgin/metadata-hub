#!/bin/bash
# Дамп сам пересоздаёт БД demo, поэтому подключаемся к postgres.
# Ошибки здесь не фатальны: итог проверяет check.sh по числу строк и FK.
echo "airlines: загрузка дампа"
gzip -dc "${SEED:-/seed}/demo-20250901-3m.sql.gz" | psql -q -o /dev/null -U "$POSTGRES_USER" -d postgres || true
