"""Проверяет развёрнутые БД и загружает метаданные. Секреты не выводит.
Запуск в Docker: docker compose run --rm loader
"""
import sys
from pathlib import Path
import psycopg2
sys.path.insert(0, str(Path(__file__).parent))
from load_metadata import ENV, SOURCES, connect, load_all

results = []
def check(name, ok, detail=""):
    results.append(bool(ok)); print(f"[{'OK' if ok else 'СБОЙ'}] {name}" + (f": {detail}" if detail else ""), flush=True)
def login(*a):
    try: connect(*a).close(); return True
    except psycopg2.OperationalError: return False

SYS = "('pg_catalog','information_schema','pg_toast','public')"
# источники из sources.json (сколько угодно) и две служебные БД
ALL = [(code, cfg[2], code) for code, cfg in SOURCES.items()] + [("metadata", "metadata", "meta"), ("templates", "templates", "tpl")]
PW = {code: cfg[4] for code, cfg in SOURCES.items()} | {"metadata": "META", "templates": "TEMPLATES"}

print("== Логины")
for svc, db, role in ALL:
    check(f"{role}_admin входит в {db}", login(svc, db, role + "_admin", ENV[PW[svc] + "_PASSWORD"]))
    if svc in SOURCES:
        check(f"{role}_ro и {role}_rw входят", login(svc, db, role + "_ro", ENV[PW[svc] + "_RO_PASSWORD"]) and login(svc, db, role + "_rw", ENV[PW[svc] + "_RW_PASSWORD"]))
codes = list(SOURCES)
if len(codes) >= 2:
    a, b = codes[0], codes[1]
    check("чужой пароль отклонён", not login(a, SOURCES[a][2], a + "_admin", ENV[PW[b] + "_PASSWORD"]))
    check("логин другой БД отклонён", not login(b, SOURCES[b][2], a + "_admin", ENV[PW[a] + "_PASSWORD"]))

print("== Права ролей (вставка откатывается)")
CASES = {"lego": ("SELECT count(*) FROM lego.inventory_parts", "INSERT INTO lego.part_categories VALUES (9999, 'test')", "DELETE FROM lego.part_categories WHERE id = 9999"),
         "f1": ("SELECT count(*) FROM f1.lap", "INSERT INTO f1.base_team (api_id, name) VALUES ('test', 'test')", "DELETE FROM f1.base_team WHERE api_id = 'test'"),
         "tpch": ("SELECT count(*) FROM tpch.lineitem", "INSERT INTO tpch.region VALUES (99, 'x', 'y')", "DELETE FROM tpch.region WHERE r_regionkey = 99")}
def attempt(conn, sql):
    try:
        conn.cursor().execute(sql); return True
    except psycopg2.Error:
        return False
    finally:
        conn.rollback()
# для известных источников проверяется вставка в конкретную таблицу, для новых только чтение и запрет DELETE
for svc in SOURCES:
    if svc not in CASES:
        ro = connect(svc, SOURCES[svc][2], svc + "_ro", ENV[PW[svc] + "_RO_PASSWORD"])
        check(f"{svc}: ro не может создать таблицу", not attempt(ro, "CREATE TABLE mh_probe (x int)"))
        ro.close()
        continue
    sel, ins, dele = CASES[svc]
    db = SOURCES[svc][2]
    ro = connect(svc, db, svc + "_ro", ENV[PW[svc] + "_RO_PASSWORD"]); rw = connect(svc, db, svc + "_rw", ENV[PW[svc] + "_RW_PASSWORD"])
    c = ro.cursor(); c.execute(sel); n = c.fetchone()[0]; ro.rollback()
    check(f"{svc}: ro читает", n > 0, str(n))
    check(f"{svc}: ro не вставляет", not attempt(ro, ins))
    check(f"{svc}: rw вставляет", attempt(rw, ins))
    check(f"{svc}: rw не удаляет", not attempt(rw, dele))
    ro.close(); rw.close()

print("== Видимость метаданных: ro против admin")
for svc, (title, port, db, ro_role, pre, *_) in SOURCES.items():
    got = {}
    for tag, user, pw in (("admin", svc + "_admin", ENV[pre + "_PASSWORD"]), ("ro", ro_role, ENV[pre + "_RO_PASSWORD"])):
        c = connect(svc, db, user, pw).cursor()
        c.execute(f"""SELECT count(*), count(c.column_default), count(*) FILTER (WHERE c.is_identity = 'YES')
                      FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name)
                      WHERE t.table_type = 'BASE TABLE' AND c.table_schema NOT IN {SYS}""")
        got[tag] = c.fetchone()
    check(f"{svc}: ro видит то же", got["admin"] == got["ro"], f"колонки, default, identity: admin {got['admin']}, ro {got['ro']}")

print("== Загрузка метаданных")
meta = load_all(); m = meta.cursor()
check("метаданные загружены", True)
for svc, (title, port, db, ro_role, pre, *_) in SOURCES.items():
    c = connect(svc, db, svc + "_admin", ENV[pre + "_PASSWORD"]).cursor()
    c.execute(f"""SELECT contype::text, count(*), count(*) FILTER (WHERE cardinality(conkey) > 1)
                  FROM pg_constraint k JOIN pg_class r ON r.oid = k.conrelid JOIN pg_namespace n ON n.oid = r.relnamespace
                  WHERE contype IN ('p', 'u', 'f', 'c') AND n.nspname NOT IN {SYS} GROUP BY 1""")
    live = {r[0]: (r[1], r[2]) for r in c.fetchall()}
    m.execute("""SELECT left(lower(constraint_type), 1), count(*), count(*) FILTER (WHERE n > 1) FROM (
                   SELECT k.constraint_id, k.constraint_type, count(cc.position) n
                   FROM meta.db_constraint k JOIN meta.db_table t USING (table_id) JOIN meta.db_schema s USING (schema_id)
                   JOIN meta.source o USING (source_id) LEFT JOIN meta.constraint_column cc USING (constraint_id)
                   WHERE o.source_code = %s GROUP BY 1, 2) x GROUP BY 1""", (svc,))
    stored = {r[0]: (r[1], r[2]) for r in m.fetchall()}
    check(f"{svc}: ключи в хранилище совпали с источником", stored == live, str(stored))
m.execute("""SELECT count(*) FROM meta.constraint_column cc JOIN meta.db_constraint k USING (constraint_id)
             JOIN meta.db_column c ON c.column_id = cc.column_id
             WHERE k.constraint_type = 'FOREIGN KEY' AND c.column_name IN ('l_partkey', 'l_suppkey')""")
if "tpch" in SOURCES:
    check("TPC-H: l_partkey и l_suppkey хранят оба FK", m.fetchone()[0] == 4)
m.execute("""SELECT string_agg(c.column_name, ',' ORDER BY cc.position) FROM meta.db_constraint k
             JOIN meta.db_table t USING (table_id) JOIN meta.constraint_column cc USING (constraint_id)
             JOIN meta.db_column c ON c.column_id = cc.column_id
             WHERE t.table_name = 'inventory_parts' AND k.constraint_type = 'PRIMARY KEY'""")
if "lego" in SOURCES:
    check("LEGO: PK inventory_parts из четырёх колонок по порядку", m.fetchone()[0] == "inventory_id,part_num,color_id,is_spare")
m.execute("""SELECT o.source_code, count(DISTINCT s.schema_id), count(DISTINCT t.table_id), count(c.column_id)
             FROM meta.source o JOIN meta.db_schema s USING (source_id) JOIN meta.db_table t USING (schema_id)
             JOIN meta.db_column c USING (table_id) GROUP BY 1 ORDER BY 1""")
print("   схем, таблиц, колонок:", m.fetchall())
meta.close()

print("== БД шаблонов (запись откатывается)")
t = connect("templates", "templates", "tpl_admin", ENV["TEMPLATES_PASSWORD"])
check("шаблон INSERT сохраняется", attempt(t, "INSERT INTO tpl.template (template_name, source_code, schema_name, table_name, sql_text) VALUES ('t', 'tpch', 'tpch', 'region', 'INSERT INTO tpch.region VALUES (%s, %s, %s)')"))
check("шаблон SELECT отклонён", not attempt(t, "INSERT INTO tpl.template (template_name, source_code, schema_name, table_name, sql_text) VALUES ('t', 'tpch', 'tpch', 'region', 'SELECT 1')"))
check("DELETE как шаблон отклонён", not attempt(t, "INSERT INTO tpl.template (template_name, source_code, schema_name, table_name, sql_text) VALUES ('t', 'tpch', 'tpch', 'region', 'DELETE FROM tpch.region')"))
t.close()

print(f"== ИТОГ: успешно {sum(results)}, сбоев {len(results) - sum(results)}")
sys.exit(0 if all(results) else 1)
