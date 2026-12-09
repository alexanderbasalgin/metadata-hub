from datetime import datetime, timezone

from cryptography.fernet import Fernet
from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .common import application, db, load_sources, remote, secret
from .contract import Access, Source, Target
from .repository import insert_id, load_snapshot, save_snapshot
from .structure import compare

app = application("MetaDesk · каталог и операции")
# Агенты всех баз из sources.json: их может быть сколько угодно.
AGENTS = {code: item["agent_url"] for code, item in load_sources().items()}


def required(row, detail="Объект не найден"):
    if row is None:
        raise HTTPException(404, detail)
    return row


# Пароль расшифровывается при обращении к источнику.
def settings(c, sid):
    r = required(
        c.execute(
            """SELECT s.*,cr.db_user,cr.db_password_enc FROM source s
          JOIN source_credential cr USING(source_id) WHERE source_id=%s""",
            (sid,),
        ).fetchone()
    )
    a = Access(**r, password=Fernet(secret("cipher")).decrypt(bytes(r["db_password_enc"])).decode())
    return r, a.model_dump()


@app.get("/sources")
def sources():
    with db("META") as c:
        rows = c.execute("""SELECT s.source_id,s.source_name,s.host,s.port,s.db_name,s.api_url,
            s.current_snapshot_id,cr.db_user FROM source s JOIN source_credential cr USING(source_id)
            ORDER BY s.source_id""").fetchall()
    for row in rows:
        row["agent"] = next((k for k, url in AGENTS.items() if url == row["api_url"]), None)
        del row["api_url"]
    return rows


# Проверяем доступ перед сохранением подключения.
def configure(sid, r):
    if r.agent not in AGENTS:
        raise HTTPException(422, "Выберите один из зарегистрированных агентов.")
    url = AGENTS[r.agent]
    a = Access(**r.model_dump()).model_dump()
    with db("META") as c:
        if sid is not None:
            old = required(
                c.execute("SELECT * FROM source WHERE source_id=%s FOR UPDATE", (sid,)).fetchone()
            )
            if (r.name, r.host, r.port, r.db_name) != (
                old["source_name"],
                old["host"],
                old["port"],
                old["db_name"],
            ):
                raise HTTPException(409, "Для другой базы или другого имени создайте отдельный источник.")
            if not r.password:
                a["password"] = settings(c, sid)[1]["password"]
        remote(url + "/ping", "POST", json=a)
        if sid is None:
            sid = insert_id(
                c,
                "source",
                "source_id",
                dict(source_name=r.name, host=r.host, port=r.port, db_name=r.db_name, api_url=url),
            )
        else:
            c.execute("UPDATE source SET api_url=%s WHERE source_id=%s", (url, sid))
        encrypted = Fernet(secret("cipher")).encrypt(a["password"].encode())
        c.execute(
            """INSERT INTO source_credential(source_id,db_user,db_password_enc) VALUES (%s,%s,%s)
          ON CONFLICT(source_id) DO UPDATE SET db_user=excluded.db_user,db_password_enc=excluded.db_password_enc,
          updated_at=now()""",
            (sid, r.db_user, encrypted),
        )
    return {"source_id": sid}


@app.post("/sources")
def add(r: Source):
    return configure(None, r)


@app.put("/sources/{sid}")
def edit(sid: int, r: Source):
    return configure(sid, r)


@app.post("/sources/{sid}/ping")
def ping(sid: int):
    with db("META") as c:
        r, a = settings(c, sid)
    return remote(r["api_url"] + "/ping", "POST", json=a)


@app.post("/sources/{sid}/diff")
def diff(sid: int):
    with db("META") as c:
        src, a = settings(c, sid)
        # Запоминаем версию, с которой сравниваем источник.
        base = src["current_snapshot_id"]
        run = insert_id(
            c, "diff_run", "run_id", dict(source_id=sid, base_snapshot_id=base, status="running")
        )
    try:
        with db("META") as c:
            # До записи отчёта удерживаем блокировку запуска.
            c.execute("SELECT 1 FROM diff_run WHERE run_id=%s FOR UPDATE", (run,))
            captured = datetime.now(timezone.utc)
            # Структуру читает агент выбранной базы.
            observation = remote(src["api_url"] + "/metadata", "POST", json=a)
            # При первой загрузке сравнивать пока не с чем.
            changes = compare(load_snapshot(c, base), observation) if base is not None else []
            snap = save_snapshot(c, sid, observation, captured)
            with c.cursor() as cur:
                cur.executemany(
                    """INSERT INTO diff_change(run_id,object_kind,object_path,operation,old_value,new_value)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    [
                        (
                            run,
                            d["kind"],
                            d["path"],
                            d["operation"],
                            None if d["old"] is None else Jsonb(d["old"]),
                            None if d["new"] is None else Jsonb(d["new"]),
                        )
                        for d in changes
                    ],
                )
            status = "initial" if base is None else "different" if changes else "equal"
            c.execute(
                """UPDATE diff_run SET observed_snapshot_id=%s,status=%s,finished_at=clock_timestamp()
                       WHERE run_id=%s""",
                (snap, status, run),
            )
    # Ошибка проверки сохраняется отдельно от снимка.
    except Exception as exc:
        message = (
            exc.detail
            if isinstance(exc, HTTPException)
            else "Не удалось прочитать или сохранить полную структуру."
        )
        with db("META") as c:
            c.execute(
                "UPDATE diff_run SET status='error',error_code=%s,finished_at=clock_timestamp() WHERE run_id=%s",
                (str(message), run),
            )
        raise HTTPException(409, f"Проверка № {run}: {message}") from exc
    return {"run_id": run, "status": status, "snapshot_id": snap, "count": len(changes)}


@app.post("/sources/{sid}/accept/{rid}")
def accept(sid: int, rid: int):
    with db("META") as c:
        src = required(c.execute("SELECT * FROM source WHERE source_id=%s FOR UPDATE", (sid,)).fetchone())
        run = required(
            c.execute("SELECT * FROM diff_run WHERE source_id=%s AND run_id=%s", (sid, rid)).fetchone()
        )
        if run["status"] not in ("initial", "different"):
            raise HTTPException(409, "Принимать можно только первичную или изменённую версию.")
        snap = run["observed_snapshot_id"]
        if src["current_snapshot_id"] == snap:
            return {"snapshot_id": snap}
        # Другой пользователь мог раньше принять свою версию.
        if run["base_snapshot_id"] != src["current_snapshot_id"]:
            raise HTTPException(409, "Уже принята другая версия. Повторите сравнение.")
        c.execute("UPDATE schema_snapshot SET accepted_at=clock_timestamp() WHERE snapshot_id=%s", (snap,))
        c.execute("UPDATE source SET current_snapshot_id=%s WHERE source_id=%s", (snap, sid))
    return {"snapshot_id": snap}


@app.get("/sources/{sid}/history")
def history(sid: int):
    with db("META") as c:
        # Ищем прерванные проверки, пропуская активные.
        c.execute(
            """UPDATE diff_run SET status='error',finished_at=clock_timestamp(),
                    error_code='Проверка прервана. Запустите сравнение повторно.'
                    WHERE run_id IN (SELECT run_id FROM diff_run WHERE source_id=%s
                      AND status='running' AND started_at < now()-interval '10 minutes'
                      FOR UPDATE SKIP LOCKED)""",
            (sid,),
        )
        return c.execute(
            """SELECT r.*, s.accepted_at FROM diff_run r
          LEFT JOIN schema_snapshot s ON s.snapshot_id=r.observed_snapshot_id
          WHERE r.source_id=%s ORDER BY run_id DESC""",
            (sid,),
        ).fetchall()


# В отчёте только объекты, у которых есть отличия.
@app.get("/sources/{sid}/reports/{rid}")
def report(sid: int, rid: int):
    with db("META") as c:
        required(
            c.execute("SELECT 1 FROM diff_run WHERE source_id=%s AND run_id=%s", (sid, rid)).fetchone()
        )
        return c.execute(
            """SELECT object_kind AS kind,object_path AS path,operation,old_value AS old,new_value AS new
                   FROM diff_change WHERE run_id=%s ORDER BY change_id""",
            (rid,),
        ).fetchall()


def snapshot(c, sid, snap=None):
    if snap is None:
        snap = required(
            c.execute("SELECT current_snapshot_id AS id FROM source WHERE source_id=%s", (sid,)).fetchone()
        )["id"]
        if snap is None:
            raise HTTPException(409, "Сначала сравните источник и примите первый снимок.")
    required(
        c.execute(
            "SELECT 1 FROM schema_snapshot WHERE source_id=%s AND snapshot_id=%s", (sid, snap)
        ).fetchone()
    )
    return load_snapshot(c, snap)


@app.get("/sources/{sid}/catalog")
def catalog(sid: int, snapshot_id: int | None = None):
    with db("META") as c:
        return snapshot(c, sid, snapshot_id)


@app.get("/sources/{sid}/compare")
def versions(sid: int, first: int, second: int):
    with db("META") as c:
        return compare(snapshot(c, sid, first), snapshot(c, sid, second))


# Передаём агенту принятое описание таблицы и параметры операции.
@app.post("/sources/{sid}/data/{action}")
def data(sid: int, action: str, r: Target):
    if action not in ("update", "record", "preview"):
        raise HTTPException(404, "Неизвестная операция.")
    with db("META") as c:
        s, a = settings(c, sid)
        t = required(
            snapshot(c, sid).get(r.schema_name, {}).get(r.table), "Таблица отсутствует в принятой версии."
        )
    return remote(
        s["api_url"] + "/" + action, "POST", json={**r.model_dump(), "access": a, "definition": t}
    )
