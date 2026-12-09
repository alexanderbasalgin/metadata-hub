from psycopg.types.json import Jsonb


def insert_id(c, table, pk, values):
    # Имена таблиц и колонок задаёт сам модуль.
    marks = ", ".join(["%s"] * len(values))
    query = f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks}) RETURNING {pk}"
    return c.execute(query, list(values.values())).fetchone()[pk]


# Записываем один снимок в связанные таблицы каталога.
def save_snapshot(c, source, schemas, captured):
    snap = insert_id(
        c,
        "schema_snapshot",
        "snapshot_id",
        dict(source_id=source, captured_at=captured, scope=Jsonb({"collection": "all-user-schemas-v1"})),
    )
    column_ids = {}
    key_ids = {}
    parts = []
    for s, tables in schemas.items():
        sid = insert_id(c, "db_schema", "schema_id", dict(snapshot_id=snap, schema_name=s))
        for t, table in tables.items():
            tid = insert_id(
                c,
                "db_table",
                "table_id",
                dict(snapshot_id=snap, schema_id=sid, table_name=t, table_type=table["type"]),
            )
            for n, col in table["columns"].items():
                column_ids[s, t, n] = insert_id(
                    c,
                    "db_column",
                    "column_id",
                    dict(
                        table_id=tid,
                        column_name=n,
                        ordinal_position=col["pos"],
                        data_type=col["type"],
                        is_nullable=col["nullable"],
                        writable=col["writable"],
                    ),
                )
            for key in table["keys"]:
                parts.append((s, t, tid, key))
    # Сначала сохраняем ключи, на которые ссылаются FK.
    parts.sort(key=lambda item: item[3]["type"] == "FOREIGN KEY")
    rows = []
    for s, t, tid, key in parts:
        ref = key_ids[tuple(key["target"])] if "target" in key else None
        kid = insert_id(
            c,
            "db_constraint",
            "constraint_id",
            dict(
                snapshot_id=snap,
                table_id=tid,
                constraint_name=key["name"],
                constraint_type=key["type"],
                properties=Jsonb(key["properties"]),
                key_origin=key["origin"],
                ref_constraint_id=ref,
            ),
        )
        key_ids[s, t, key["name"], key["origin"]] = kid
        # Для каждой позиции FK сохраняем соответствующую целевую колонку.
        for i, n in enumerate(key["columns"]):
            target_col = column_ids[(*key["target"][:2], key["refs"][i])] if ref else None
            rows.append((kid, i + 1, column_ids[s, t, n], tid, ref, target_col, key["type"]))
    with c.cursor() as cur:
        cur.executemany(
            """INSERT INTO constraint_column
          (constraint_id,ordinal_position,column_id,table_id,ref_constraint_id,ref_column_id,constraint_type)
          VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            rows,
        )
    return snap


# Собираем дерево снимка обратно по сохранённым ID.
def load_snapshot(c, snap):
    schemas = {}
    tables = {}
    cols = {}
    keys = {}
    for r in c.execute(
        "SELECT schema_name FROM db_schema WHERE snapshot_id=%s ORDER BY schema_name", (snap,)
    ):
        schemas[r["schema_name"]] = {}
    for r in c.execute(
        """SELECT t.*,s.schema_name FROM db_table t JOIN db_schema s USING(schema_id)
                            WHERE t.snapshot_id=%s ORDER BY s.schema_name,t.table_name""",
        (snap,),
    ):
        definition = {"type": r["table_type"], "columns": {}, "keys": []}
        schemas[r["schema_name"]][r["table_name"]] = definition
        tables[r["table_id"]] = (r["schema_name"], r["table_name"], definition)
    for r in c.execute(
        """SELECT a.* FROM db_column a JOIN db_table t USING(table_id)
                            WHERE t.snapshot_id=%s ORDER BY a.table_id,a.ordinal_position""",
        (snap,),
    ):
        cols[r["column_id"]] = r["column_name"]
        tables[r["table_id"]][2]["columns"][r["column_name"]] = dict(
            pos=r["ordinal_position"],
            type=r["data_type"],
            nullable=r["is_nullable"],
            writable=r["writable"],
        )
    refs = {}
    for r in c.execute(
        """SELECT * FROM db_constraint WHERE snapshot_id=%s
                            ORDER BY constraint_name,key_origin""",
        (snap,),
    ):
        s, t, definition = tables[r["table_id"]]
        key = dict(
            name=r["constraint_name"],
            origin=r["key_origin"],
            type=r["constraint_type"],
            columns=[],
            properties=r["properties"],
        )
        kid = r["constraint_id"]
        keys[kid] = (key, [s, t, key["name"], key["origin"]])
        if r["ref_constraint_id"] is not None:
            refs[kid] = r["ref_constraint_id"]
            key["refs"] = []
        definition["keys"].append(key)
    for kid, ref in refs.items():
        keys[kid][0]["target"] = keys[ref][1]
    for r in c.execute(
        """SELECT p.* FROM constraint_column p JOIN db_constraint k USING(constraint_id)
        WHERE k.snapshot_id=%s ORDER BY p.constraint_id,p.ordinal_position""",
        (snap,),
    ):
        key = keys[r["constraint_id"]][0]
        key["columns"].append(cols[r["column_id"]])
        if r["ref_column_id"] is not None:
            key["refs"].append(cols[r["ref_column_id"]])
    return schemas
