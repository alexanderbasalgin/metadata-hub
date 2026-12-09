from fastapi import HTTPException

# Пользовательские схемы, таблицы и колонки источника.
SCHEMAS = """
 SELECT nspname AS name, has_schema_privilege(oid,'USAGE') AS readable
 FROM pg_namespace
 WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' ORDER BY 1
"""
TABLES = """
 SELECT n.nspname AS s, c.relname AS t, c.relkind,
        v.table_type
 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 LEFT JOIN information_schema.tables v ON (v.table_schema,v.table_name)=(n.nspname,c.relname)
 WHERE n.nspname=ANY(%s) AND c.relkind IN ('r','p','v') ORDER BY 1,2
"""
COLUMNS = """
 SELECT n.nspname AS s,c.relname AS t,a.attname AS name,a.attnum AS pos,
        format_type(a.atttypid,a.atttypmod) AS type, v.is_nullable='YES' AS nullable,
        a.attgenerated='' AND a.attidentity='' AS writable
 FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
 JOIN pg_namespace n ON n.oid=c.relnamespace
 LEFT JOIN information_schema.columns v
   ON (v.table_schema,v.table_name,v.column_name)=(n.nspname,c.relname,a.attname)
 WHERE n.nspname=ANY(%s) AND c.relkind IN ('r','p','v') AND a.attnum>0 AND NOT a.attisdropped
 ORDER BY 1,2,4
"""
# Позиция в conkey соответствует позиции в confkey.
KEYS = """
 SELECT n.nspname AS s,c.relname AS t,k.conname AS name,k.contype AS kind,
        ARRAY(SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY u(col,pos)
              JOIN pg_attribute a ON (a.attrelid,a.attnum)=(k.conrelid,u.col) ORDER BY u.pos) AS cols,
        rn.nspname AS rs,rc.relname AS rt,coalesce(rk.conname,idx.relname) AS rk,
        CASE WHEN rk.oid IS NULL THEN 'unique_index' ELSE 'constraint' END AS origin,
        ARRAY(SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY u(col,pos)
              JOIN pg_attribute a ON (a.attrelid,a.attnum)=(k.confrelid,u.col) ORDER BY u.pos) AS refs,
        k.confupdtype AS on_update,k.confdeltype AS on_delete,k.confmatchtype AS match_type,
        k.condeferrable AS deferrable,k.condeferred AS initially_deferred
 FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
 LEFT JOIN pg_class rc ON rc.oid=k.confrelid LEFT JOIN pg_namespace rn ON rn.oid=rc.relnamespace
 LEFT JOIN pg_constraint rk ON k.contype='f' AND rk.conrelid=k.confrelid AND rk.conindid=k.conindid
                           AND rk.contype IN ('p','u')
 LEFT JOIN pg_class idx ON idx.oid=k.conindid
 WHERE k.contype IN ('p','u','f') AND n.nspname=ANY(%s) ORDER BY 1,2,3
"""
# Внешний ключ может ссылаться и на отдельный уникальный индекс.
INDEX_TARGETS = """
 SELECT n.nspname AS s,c.relname AS t,ix.relname AS name,
        ARRAY(SELECT a.attname FROM unnest(i.indkey) WITH ORDINALITY u(col,pos)
              JOIN pg_attribute a ON (a.attrelid,a.attnum)=(i.indrelid,u.col)
              WHERE pos<=i.indnkeyatts ORDER BY pos) AS cols
 FROM pg_index i JOIN pg_class ix ON ix.oid=i.indexrelid JOIN pg_class c ON c.oid=i.indrelid
 JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s)
 AND EXISTS (SELECT 1 FROM pg_constraint f WHERE f.contype='f' AND f.conindid=i.indexrelid)
 AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.contype IN ('p','u') AND k.conindid=i.indexrelid)
 ORDER BY 1,2,3
"""


# Собираем дерево: схема → таблица → колонки и ключи.
def capture(conn):
    schemas = {}
    for r in conn.execute(SCHEMAS):
        if not r["readable"]:
            raise HTTPException(403, "Нет USAGE на схему " + r["name"] + ". Снимок не принят.")
        schemas[r["name"]] = {}
    scope = (list(schemas),)
    for r in conn.execute(TABLES, scope):
        if not r["table_type"]:
            raise HTTPException(403, f"Нет полного доступа к {r['s']}.{r['t']}.")
        schemas[r["s"]][r["t"]] = {"type": r["table_type"], "columns": {}, "keys": []}
    for r in conn.execute(COLUMNS, scope):
        if r["nullable"] is None:
            raise HTTPException(403, f"Нет доступа к полю {r['s']}.{r['t']}.{r['name']}.")
        schemas[r["s"]][r["t"]]["columns"][r["name"]] = {
            k: r[k] for k in ("pos", "type", "nullable", "writable")
        }
    for r in conn.execute(KEYS, scope):
        key = {
            "name": r["name"],
            "origin": "constraint",
            "type": {"p": "PRIMARY KEY", "u": "UNIQUE", "f": "FOREIGN KEY"}[r["kind"]],
            "columns": r["cols"],
            "properties": {k: r[k] for k in ("deferrable", "initially_deferred")},
        }
        if r["kind"] == "f":
            key.update(target=[r["rs"], r["rt"], r["rk"], r["origin"]], refs=r["refs"])
            key["properties"].update({k: r[k] for k in ("on_update", "on_delete", "match_type")})
        schemas[r["s"]][r["t"]]["keys"].append(key)
    for r in conn.execute(INDEX_TARGETS, scope):
        schemas[r["s"]][r["t"]]["keys"].append(
            dict(name=r["name"], origin="unique_index", type="UNIQUE", columns=r["cols"], properties={})
        )
    # У каждой ссылки должны существовать обе стороны.
    for tables in schemas.values():
        for t in tables.values():
            t["keys"].sort(key=lambda k: (k["name"], k["origin"]))
            for k in t["keys"]:
                if "target" in k:
                    s, tab, name, origin = k["target"]
                    candidates = schemas.get(s, {}).get(tab, {}).get("keys", [])
                    if not any(
                        a["name"] == name
                        and a["origin"] == origin
                        and sorted(a["columns"]) == sorted(k["refs"])
                        for a in candidates
                    ) or len(k["refs"]) != len(k["columns"]):
                        raise HTTPException(409, "Неполное описание внешнего ключа " + k["name"])
    return schemas


def primary(table):
    return next((k["columns"] for k in table["keys"] if k["type"] == "PRIMARY KEY"), [])


# По полному имени объекта находим его в обоих снимках.
def flatten(schemas):
    index = {}
    for s, tables in schemas.items():
        index[("schema", s)] = {}
        for t, table in tables.items():
            index[("table", s, t)] = {"type": table["type"]}
            for name, col in table["columns"].items():
                index[("column", s, t, name)] = col
            for k in table["keys"]:
                index[("key", s, t, k["name"], k["origin"])] = k
    return index


def compare(base, observed):
    a, b = flatten(base), flatten(observed)
    result = []
    # Проверяем объекты, встречающиеся хотя бы в одном снимке.
    for path in sorted(a.keys() | b.keys()):
        if a.get(path) != b.get(path):
            result.append(
                dict(
                    kind=path[0],
                    path=list(path[1:]),
                    operation="added" if path not in a else "removed" if path not in b else "changed",
                    old=a.get(path),
                    new=b.get(path),
                )
            )
    return result
