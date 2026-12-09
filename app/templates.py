from uuid import UUID

from fastapi import HTTPException
from psycopg import sql

from .common import application, db
from .contract import Template

app = application("MetaDesk · шаблоны")


# Список для выбора в интерфейсе.
@app.get("/templates")
def list_templates():
    with db("TEMPLATES") as c:
        return c.execute("SELECT * FROM template ORDER BY template_name").fetchall()


@app.get("/templates/{tid}")
def get(tid: int):
    with db("TEMPLATES") as c:
        row = c.execute("SELECT * FROM template WHERE template_id=%s", (tid,)).fetchone()
        if not row:
            raise HTTPException(404, "Шаблон не найден.")
        # Восстанавливаем ключ в том порядке, в котором он был сохранён.
        row["keys"] = {
            r["column_name"]: r["key_value"]
            for r in c.execute(
                "SELECT * FROM template_key_value WHERE template_id=%s ORDER BY ordinal_position", (tid,)
            )
        }
        row["changes"] = {
            r["column_name"]: r["new_value"]
            for r in c.execute(
                "SELECT * FROM template_set_value WHERE template_id=%s ORDER BY column_name", (tid,)
            )
        }
        return row


# Поиск хранит ключ, обновление — ещё и новые значения.
@app.post("/templates")
def create(r: Template):
    if not r.keys or (r.operation == "UPDATE") != bool(r.changes) or set(r.keys) & set(r.changes):
        raise HTTPException(422, "Проверьте ключ и поля изменения.")
    with db("TEMPLATES") as c:
        table = sql.Identifier(r.schema_name, r.table)
        where = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(n)) for n in r.keys)
        if r.operation == "SELECT":
            display = sql.SQL("SELECT * FROM {} WHERE {}").format(table, where)
        else:
            assignments = sql.SQL(", ").join(
                sql.SQL("{} = %s").format(sql.Identifier(n)) for n in r.changes
            )
            display = sql.SQL("UPDATE {} SET {} WHERE {}").format(table, assignments, where)
        tid = c.execute(
            """INSERT INTO template(template_name,template_type,source_name,schema_name,table_name,sql_text)
            VALUES (%s,%s,%s,%s,%s,%s) RETURNING template_id""",
            (r.name, r.operation, r.source, r.schema_name, r.table, display.as_string(c)),
        ).fetchone()["template_id"]
        with c.cursor() as cur:
            cur.executemany(
                "INSERT INTO template_key_value VALUES(%s,%s,%s,%s)",
                [(tid, i, n, v) for i, (n, v) in enumerate(r.keys.items(), 1)],
            )
            cur.executemany(
                "INSERT INTO template_set_value VALUES(%s,%s,%s)",
                [(tid, n, v) for n, v in r.changes.items()],
            )
    return {"template_id": tid}


# Повторная доставка события не увеличит счётчик дважды.
@app.post("/templates/{tid}/use/{execution}")
def used(tid: int, execution: UUID):
    with db("TEMPLATES") as c:
        row = c.execute(
            "INSERT INTO execution VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING template_id",
            (execution, tid),
        ).fetchone()
        if row:
            c.execute(
                "UPDATE template SET used_count=used_count+1,last_used_at=now() WHERE template_id=%s",
                (tid,),
            )
    return {"ok": True}


@app.delete("/templates/{tid}")
def delete(tid: int):
    with db("TEMPLATES") as c:
        c.execute("DELETE FROM template WHERE template_id=%s", (tid,))
    return {"ok": True}
