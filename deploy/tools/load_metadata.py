"""Загружает структуру внешних БД в хранилище метаданных.

Подключается к источникам под ролью чтения, к хранилищу под meta_admin.
Пароли берутся из окружения или из deploy/.env. Повторный запуск заменяет данные источника.
Список внешних БД берётся из sources.json, их число не ограничено.
Источники, которых больше нет в sources.json, удаляются из хранилища вместе с историей сверок.
Адрес по умолчанию хост:порт из sources.json (имя сервиса и 5432 внутри сети Docker); MH_ADDR_<КОД>=host:port его заменяет.
"""
import json
import os
from pathlib import Path
import psycopg2

_env_file = Path(__file__).resolve().parents[1] / "deploy" / ".env"
ENV = dict(l.strip().split("=", 1) for l in _env_file.read_text().splitlines() if "=" in l and not l.startswith("#")) if _env_file.exists() else {}
ENV.update(os.environ)
_here = Path(__file__).resolve().parents[1]
_sources_file = Path(ENV.get("MH_SOURCES_FILE") or _here / "sources.json")
# код: (название, опубликованный порт, БД, роль чтения, префикс паролей, хост, порт в сети Docker)
SOURCES = {s["code"]: (s.get("title", s["code"]), int(s.get("published_port", s.get("port", 5432))), s.get("dbname", s["code"]),
                       s.get("read_role", s["code"] + "_ro"), s.get("env_prefix", s["code"].upper()),
                       s.get("host", s["code"]), int(s.get("port", 5432)))
           for s in json.loads(_sources_file.read_text(encoding="utf-8"))["sources"]}
SKIP = "('pg_catalog','information_schema','pg_toast','public')"
KIND = {"p": "PRIMARY KEY", "u": "UNIQUE", "f": "FOREIGN KEY", "c": "CHECK"}
RULE = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}

def connect(service, db, user, password):
    default = f"{SOURCES[service][5]}:{SOURCES[service][6]}" if service in SOURCES else f"{service}:5432"
    host, port = ENV.get("MH_ADDR_" + service.upper(), default).rsplit(":", 1)
    return psycopg2.connect(host=host, port=int(port), dbname=db, user=user, password=password, connect_timeout=10)

def load(m, code, cfg):
    title, port, db, user, prefix, *_ = cfg
    src = connect(code, db, user, ENV[prefix + "_RO_PASSWORD"]); s = src.cursor()
    m.execute("DELETE FROM meta.source WHERE source_code = %s", (code,))
    m.execute("""INSERT INTO meta.source (source_code, title, host, port, db_name, credential_ref)
                 VALUES (%s, %s, '127.0.0.1', %s, %s, %s) RETURNING source_id""", (code, title, port, db, code))
    sid = m.fetchone()[0]
    m.execute("INSERT INTO meta.sync_run (source_id, run_kind) VALUES (%s, 'LOAD') RETURNING run_id", (sid,))
    run = m.fetchone()[0]
    s.execute(f"""SELECT table_schema, table_name FROM information_schema.tables
                  WHERE table_type = 'BASE TABLE' AND table_schema NOT IN {SKIP} ORDER BY 1, 2""")
    schemas, tables, cols = {}, {}, {}
    for sc, tb in s.fetchall():
        if sc not in schemas:
            m.execute("INSERT INTO meta.db_schema (source_id, schema_name) VALUES (%s, %s) RETURNING schema_id", (sid, sc))
            schemas[sc] = m.fetchone()[0]
        m.execute("INSERT INTO meta.db_table (schema_id, table_name) VALUES (%s, %s) RETURNING table_id", (schemas[sc], tb))
        tables[sc, tb] = m.fetchone()[0]
    s.execute(f"""SELECT table_schema, table_name, column_name, ordinal_position, data_type, udt_name,
                         character_maximum_length, numeric_precision, numeric_scale, is_nullable = 'YES',
                         column_default, is_identity = 'YES', is_generated = 'ALWAYS'
                  FROM information_schema.columns WHERE table_schema NOT IN {SKIP}""")
    for r in s.fetchall():
        if (r[0], r[1]) in tables:
            m.execute("""INSERT INTO meta.db_column (table_id, column_name, ordinal_position, data_type, udt_name,
                             char_max_length, numeric_precision, numeric_scale, is_nullable, column_default, is_identity, is_generated)
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING column_id""", (tables[r[0], r[1]], *r[2:]))
            cols[r[0], r[1], r[2]] = m.fetchone()[0]
    s.execute(f"""SELECT n.nspname, c.relname, k.conname, k.contype, rn.nspname, rc.relname, k.confupdtype, k.confdeltype,
                         pg_get_constraintdef(k.oid),
                         (SELECT array_agg(a.attname ORDER BY u.o) FROM unnest(k.conkey) WITH ORDINALITY u(n, o)
                          JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.n),
                         (SELECT array_agg(a.attname ORDER BY u.o) FROM unnest(k.confkey) WITH ORDINALITY u(n, o)
                          JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.n)
                  FROM pg_constraint k
                  JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
                  LEFT JOIN pg_class rc ON rc.oid = k.confrelid LEFT JOIN pg_namespace rn ON rn.oid = rc.relnamespace
                  WHERE k.contype IN ('p', 'u', 'f', 'c') AND n.nspname NOT IN {SKIP}""")
    for sc, tb, name, kind, rs, rt, up, de, definition, kc, rc in s.fetchall():
        fk = kind == "f"
        m.execute("""INSERT INTO meta.db_constraint (table_id, constraint_name, constraint_type, ref_table_id, update_rule, delete_rule, check_clause)
                     VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING constraint_id""",
                  (tables[sc, tb], name, KIND[kind], tables[rs, rt] if fk else None,
                   RULE[up] if fk else None, RULE[de] if fk else None, definition if kind == "c" else None))
        cid = m.fetchone()[0]
        for i, col in enumerate(kc or [], 1):
            m.execute("INSERT INTO meta.constraint_column VALUES (%s, %s, %s, %s)",
                      (cid, i, cols[sc, tb, col], cols[rs, rt, rc[i - 1]] if fk else None))
    m.execute("UPDATE meta.sync_run SET finished_at = now(), status = 'APPLIED' WHERE run_id = %s", (run,))
    src.close()

def load_all():
    meta = connect("metadata", "metadata", "meta_admin", ENV["META_PASSWORD"])
    with meta, meta.cursor() as m:
        m.execute("DELETE FROM meta.source WHERE source_code <> ALL(%s) RETURNING source_code", (list(SOURCES),))
        for (code,) in m.fetchall():
            print("удалён из хранилища источник, которого больше нет:", code)
        for code, cfg in SOURCES.items():
            load(m, code, cfg)
    return meta

if __name__ == "__main__":
    load_all().close()
    print("метаданные загружены:", ", ".join(SOURCES))
