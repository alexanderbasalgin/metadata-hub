#!/bin/bash
echo "adventureworks: загрузка CSV"
work="$(mktemp -d)"
tar -xzf "${SEED:-/seed}/adventureworks.tar.gz" -C "$work"
( cd "$work" && psql -q -o /dev/null -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f install.sql ) || true
rm -rf "$work"
