import psycopg
from fastapi import HTTPException
from psycopg import sql
from psycopg.rows import dict_row

from .common import application
from .contract import Access, AgentRequest
from .structure import capture, primary

app = application("MetaDesk · агент источника")


# Подключение к выбранной учебной базе.
def connect(a):
    return psycopg.connect(
        host=a.host,
        port=a.port,
        dbname=a.db_name,
        user=a.db_user,
        password=a.password,
        connect_timeout=6,
        row_factory=dict_row,
        options="-c search_path=pg_catalog -c statement_timeout=45000 -c lock_timeout=5000 -c timezone=UTC -c datestyle=ISO,YMD",
    )


@app.post("/ping")
def ping(a: Access):
    with connect(a) as c:
        return c.execute("SELECT current_database() AS database, current_user AS username").fetchone()


@app.post("/metadata")
def metadata(a: Access):
    with connect(a) as c:
        # Все запросы каталога видят одно состояние базы.
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return capture(c)


def record_operation(r, action):
    relation = sql.Identifier(r.schema_name, r.table)
    with connect(r.access) as c:
        c.execute(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ" + (" READ ONLY" if action != "update" else "")
        )
        if action == "update":
            c.execute(sql.SQL("LOCK TABLE {} IN ROW EXCLUSIVE MODE").format(relation))
        # Проверяем, что таблица ещё соответствует принятому снимку.
        definition = capture(c).get(r.schema_name, {}).get(r.table)
        if not definition or definition != r.definition:
            raise HTTPException(
                409, "Структура таблицы изменилась. Выполните сравнение и примите актуальный снимок."
            )
        cols = definition["columns"]
        # Выбираем свободное имя для служебной метки.
        token_col = "__row_revision"
        while token_col in cols:
            token_col += "_"
        fields = [sql.SQL("{}::text AS {}").format(sql.Identifier(n), sql.Identifier(n)) for n in cols]
        if action == "preview":
            projection = sql.SQL(", ").join(fields) if fields else sql.SQL("*")
            return {
                "rows": c.execute(
                    sql.SQL("SELECT {} FROM {} LIMIT 50").format(projection, relation)
                ).fetchall()
            }
        # Для поиска нужны все части первичного ключа.
        pk = primary(definition)
        if not pk or definition["type"] != "BASE TABLE":
            raise HTTPException(422, "Для этой операции нужна обычная таблица с первичным ключом.")
        if set(pk) != set(r.keys):
            raise HTTPException(422, "Укажите значения всех и только полей первичного ключа.")
        predicate = sql.SQL(" AND ").join(sql.SQL("{}=%s").format(sql.Identifier(n)) for n in pk)
        # Метка изменится, если строку перезапишут.
        version = sql.SQL("concat(tableoid::text, '/', ctid::text, '/', xmin::text)")
        fields.append(sql.SQL("{} AS {}").format(version, sql.Identifier(token_col)))
        projection = sql.SQL(", ").join(fields)
        values = [r.keys[n] for n in pk]
        if action == "record":
            query = sql.SQL("SELECT {} FROM {} WHERE {} LIMIT 2").format(projection, relation, predicate)
        else:
            if not r.version or not r.changes:
                raise HTTPException(422, "Сначала найдите запись и укажите изменённые поля.")
            for n, v in r.changes.items():
                if n not in cols or n in pk or not cols[n]["writable"]:
                    raise HTTPException(422, "Поле недоступно для изменения: " + n)
                if v is None and not cols[n]["nullable"]:
                    raise HTTPException(422, "Поле не допускает NULL: " + n)
            # Имена полей и их значения передаются раздельно.
            assignments = sql.SQL(", ").join(sql.SQL("{}=%s").format(sql.Identifier(n)) for n in r.changes)
            query = sql.SQL("UPDATE {} SET {} WHERE {} AND {}=%s RETURNING {}").format(
                relation, assignments, predicate, version, projection
            )
            values = list(r.changes.values()) + values + [r.version]
        rows = c.execute(query, values).fetchall()
        # Успешная операция должна затронуть ровно одну запись.
        if len(rows) != 1:
            if action == "record" and not rows:
                raise HTTPException(404, "Запись с таким ключом не найдена.")
            raise HTTPException(409, "Запись изменилась, исчезла или ключ неоднозначен. Повторите поиск.")
        row = rows[0]
        return {"version": row.pop(token_col), "row": row}


@app.post("/record")
def record(r: AgentRequest):
    return record_operation(r, "record")


@app.post("/update")
def update(r: AgentRequest):
    return record_operation(r, "update")


@app.post("/preview")
def preview(r: AgentRequest):
    return record_operation(r, "preview")
