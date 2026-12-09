"""Standalone integration check. Uses an isolated PostgreSQL cluster, never user databases."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import json

import httpx
import psycopg
from cryptography.fernet import Fernet
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
names = ["fixture_air", "fixture_employees", "fixture_aw"]
# Четвёртая база подключается только строкой в sources.json.
abc_ddl = """
CREATE SCHEMA demo;
CREATE TABLE demo.a(a int, b int, name text, PRIMARY KEY(a,b));
CREATE TABLE demo.b(id int PRIMARY KEY, a int NOT NULL, b int NOT NULL, FOREIGN KEY(a,b) REFERENCES demo.a(a,b));
CREATE TABLE demo.c(id int PRIMARY KEY, a int NOT NULL, b int NOT NULL, FOREIGN KEY(a,b) REFERENCES demo.a(a,b));
"""
ddl = """
CREATE SCHEMA bookings;
CREATE TABLE bookings.trip(ticket_no text, flight_id int, PRIMARY KEY(ticket_no,flight_id));
CREATE TABLE bookings.boarding_passes(ticket_no text, flight_id int, seat_no varchar(8), note text,
 PRIMARY KEY(ticket_no,flight_id), FOREIGN KEY(flight_id,ticket_no) REFERENCES bookings.trip(flight_id,ticket_no));
INSERT INTO bookings.trip VALUES ('0001',12),('0001',13);
INSERT INTO bookings.boarding_passes VALUES ('0001',12,'12A',NULL),('0001',13,'10A',NULL);
CREATE TABLE bookings.seats(aircraft_code char(3), seat_no varchar(4), fare_conditions text,
 PRIMARY KEY(aircraft_code,seat_no));
INSERT INTO bookings.seats VALUES ('320','1A','Business'),('320','2A','Business');
CREATE VIEW bookings.seat_numbers AS SELECT seat_no FROM bookings.boarding_passes;
CREATE TABLE bookings.without_key(n int);
CREATE TABLE bookings.employee(id integer PRIMARY KEY, amount numeric(10,2), info jsonb);
INSERT INTO bookings.employee VALUES (1,12.35,'{"x":true}');
CREATE UNIQUE INDEX employee_amount ON bookings.employee(amount);
CREATE TABLE bookings.source_ref(id int PRIMARY KEY, amount numeric(10,2) REFERENCES bookings.employee(amount));
"""


def launch(stack, cmd, path):
    log = stack.enter_context(open(path, "w"))
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=log)

    def stop():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    stack.callback(stop)


def ready(fn):
    err = None
    for _ in range(160):
        try:
            fn()
            return
        except Exception as exc:
            err = exc
            time.sleep(0.12)
    raise RuntimeError("Сервис не запустился") from err


# Для проверки создаём отдельный временный кластер.
def main():
    bin_dir = os.environ.get("PG_BIN")

    def pg(cmd):
        path = str(Path(bin_dir) / cmd) if bin_dir else shutil.which(cmd)
        if not path:
            raise RuntimeError("Укажите PG_BIN с initdb и postgres.")
        return path

    with tempfile.TemporaryDirectory(prefix="metadesk-check-") as wd, ExitStack() as stack:
        root = Path(wd)
        with ExitStack() as ports:
            sockets = [ports.enter_context(socket.socket()) for _ in range(8)]
            for s in sockets:
                s.bind(("127.0.0.1", 0))
            dbport, *appports = [s.getsockname()[1] for s in sockets]
        env = os.environ
        env.update(
            META_HOST="127.0.0.1",
            TEMPLATES_HOST="127.0.0.1",
            META_PORT=str(dbport),
            TEMPLATES_PORT=str(dbport),
            META_NAME="meta_db",
            TEMPLATES_NAME="templates_db",
            STORE_USER="app",
            SECRET_DIR=str(root),
            NO_PROXY="localhost,127.0.0.1",
            no_proxy="localhost,127.0.0.1",
        )
        profile = ["airlines", "employees", "adventureworks"]
        urls = [f"http://127.0.0.1:{port}" for port in appports]
        for slot, url in zip(profile, urls):
            env[slot.upper() + "_AGENT"] = url
        meta, tpl = urls[3:5]
        abc_agent = urls[6]
        # Копия sources.json с четвёртой базой; код сервисов не меняется.
        listed = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
        listed["sources"].append({"code": "abc", "title": "Пример A/B/C", "agent_url": abc_agent})
        (root / "sources.json").write_text(json.dumps(listed, ensure_ascii=False), encoding="utf-8")
        env["SOURCES_FILE"] = str(root / "sources.json")
        env["META_URL"] = meta
        env["TEMPLATE_URL"] = tpl
        (root / "db_password").write_text("fixture-only")
        (root / "cipher").write_bytes(Fernet.generate_key())
        subprocess.run(
            [
                pg("initdb"),
                "-D",
                str(root / "data"),
                "-U",
                "app",
                "-A",
                "trust",
                "--no-locale",
                "--encoding=UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        launch(
            stack,
            [
                pg("postgres"),
                "-D",
                str(root / "data"),
                "-h",
                "127.0.0.1",
                "-p",
                str(dbport),
                "-c",
                "unix_socket_directories=",
            ],
            root / "postgres.log",
        )

        def conn(name):
            return psycopg.connect(host="127.0.0.1", port=dbport, user="app", dbname=name, autocommit=True)

        ready(lambda: conn("postgres").close())
        with conn("postgres") as c:
            for name in ["meta_db", "templates_db", *names, "fixture_abc"]:
                c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        for name, path in [("meta_db", "meta.sql"), ("templates_db", "templates.sql")]:
            with conn(name) as c:
                c.execute((ROOT / "sql" / path).read_text(encoding="utf-8"))
        for name in names:
            with conn(name) as c:
                c.execute(ddl)
        with conn("fixture_abc") as c:
            c.execute(abc_ddl)
        for module, port in zip(["agent", "agent", "agent", "meta", "templates", None, "agent"], appports):
            if module is None:
                continue
            launch(
                stack,
                [sys.executable, "-m", "uvicorn", f"app.{module}:app", "--port", str(port)],
                root / f"{port}.log",
            )
        launch(
            stack,
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "ui.py",
                "--server.address=127.0.0.1",
                f"--server.port={appports[5]}",
                "--server.headless=true",
            ],
            root / "ui.log",
        )
        client = stack.enter_context(httpx.Client(trust_env=False, timeout=30))

        def request(method, url, body=None, code=200):
            res = client.request(method, url, json=body)
            if res.status_code != code:
                time.sleep(0.18)
                logs = "\n".join(
                    p.read_text(errors="replace")[-1700:]
                    for p in root.glob("*.log")
                    if p.name != "postgres.log"
                )
                raise AssertionError(f"{method} {url}: {res.status_code}, {res.text[:400]}\n{logs}")
            return res.json()

        for url in urls[:5] + [abc_agent]:
            ready(lambda: client.get(url + "/health").raise_for_status())
        ready(lambda: client.get(urls[5] + "/_stcore/health").raise_for_status())
        print("OK  PostgreSQL, пять REST-сервисов и веб-интерфейс", flush=True)

        def post(path, body=None, code=200):
            return request("POST", meta + path, body, code)

        def get(path):
            return request("GET", meta + path)

        for i, (slot, name) in enumerate(zip(profile, names), 1):
            r = post(
                "/sources",
                dict(
                    name=slot,
                    agent=slot,
                    db_name=name,
                    db_user="app",
                    password="fixture-only",
                    host="127.0.0.1",
                    port=dbport,
                ),
            )
            assert r["source_id"] == i
            run = post(f"/sources/{i}/diff")
            assert run["status"] == "initial"
            post(f"/sources/{i}/accept/{run['run_id']}")
            assert post(f"/sources/{i}/diff")["status"] == "equal"
        print("OK  Три подключения, начальные снимки, принятие и повторное сравнение", flush=True)
        # Четвёртая база из sources.json и составные ключи A, B, C в хранилище.
        r = post("/sources", dict(name="abc", agent="abc", db_name="fixture_abc", db_user="app",
                                  password="fixture-only", host="127.0.0.1", port=dbport))
        run = post(f"/sources/{r['source_id']}/diff")
        post(f"/sources/{r['source_id']}/accept/{run['run_id']}")
        with psycopg.connect(host="127.0.0.1", port=dbport, user="app", dbname="meta_db") as c:
            rows = c.execute("""
                SELECT t.table_name, k.constraint_type, p.ordinal_position, a.column_name,
                       rt.table_name || '.' || ra.column_name
                FROM meta_v2.constraint_column p
                JOIN meta_v2.db_constraint k USING (constraint_id)
                JOIN meta_v2.db_table t ON t.table_id = k.table_id
                JOIN meta_v2.db_column a ON a.column_id = p.column_id
                LEFT JOIN meta_v2.db_column ra ON ra.column_id = p.ref_column_id
                LEFT JOIN meta_v2.db_table rt ON rt.table_id = ra.table_id
                WHERE k.snapshot_id = %s AND k.constraint_type <> 'UNIQUE'
                ORDER BY 1, 2 DESC, 3""", (run["snapshot_id"],)).fetchall()
        assert rows == [
            ("a", "PRIMARY KEY", 1, "a", None), ("a", "PRIMARY KEY", 2, "b", None),
            ("b", "PRIMARY KEY", 1, "id", None),
            ("b", "FOREIGN KEY", 1, "a", "a.a"), ("b", "FOREIGN KEY", 2, "b", "a.b"),
            ("c", "PRIMARY KEY", 1, "id", None),
            ("c", "FOREIGN KEY", 1, "a", "a.a"), ("c", "FOREIGN KEY", 2, "b", "a.b"),
        ], rows
        print("OK  Четвёртая база из sources.json, ключи A, B, C в db_constraint и constraint_column", flush=True)
        # Проверяем порядок колонок составного внешнего ключа.
        assert "password" not in str(get("/sources"))
        cat = get("/sources/1/catalog")["bookings"]
        fk = next(k for k in cat["boarding_passes"]["keys"] if k["type"] == "FOREIGN KEY")
        assert fk["columns"] == ["flight_id", "ticket_no"] and fk["refs"] == ["flight_id", "ticket_no"]
        assert any(k.get("target", [""])[-1] == "unique_index" for k in cat["source_ref"]["keys"])
        print("OK  Составной FK с обратным порядком и FK на отдельный уникальный индекс", flush=True)
        old = get("/sources")[0]["current_snapshot_id"]
        target = dict(
            schema_name="bookings", table="boarding_passes", keys={"ticket_no": "0001", "flight_id": "12"}
        )
        endpoint = "/sources/1/data/"
        assert len(post(endpoint + "preview", dict(schema_name="bookings", table="seat_numbers"))["rows"]) == 2
        row = post(endpoint + "record", target)
        next_row = post(
            endpoint + "update",
            {**target, "version": row["version"], "changes": {"seat_no": "14C", "note": None}},
        )
        assert next_row["row"]["seat_no"] == "14C" and next_row["row"]["note"] is None
        post(endpoint + "update", {**target, "version": row["version"], "changes": {"seat_no": "15C"}}, 409)
        post(
            endpoint + "update",
            {**target, "version": next_row["version"], "changes": {"ticket_no": "new"}},
            422,
        )
        post(endpoint + "record", {**target, "keys": {"ticket_no": "0001"}}, 422)
        post(endpoint + "record", {**target, "keys": {"ticket_no": "unknown", "flight_id": "99"}}, 404)
        assert (
            post(endpoint + "record", {**target, "keys": {"ticket_no": "0001", "flight_id": "13"}})["row"][
                "seat_no"
            ]
            == "10A"
        )
        assert post("/sources/1/diff")["status"] == "equal"
        print(
            "OK  SELECT/UPDATE по полному PK, NULL, конфликт, запрет изменения PK, изоляция соседней строки",
            flush=True,
        )
        with conn(names[0]) as c:
            c.execute("ALTER TABLE bookings.boarding_passes ADD COLUMN boarding_group text")
        post(endpoint + "record", target, 409)
        first = post("/sources/1/diff")
        second = post("/sources/1/diff")
        assert first["status"] == "different" and first["count"] == 1
        result = get("/sources/1/reports/" + str(first["run_id"]))
        assert (
            result[0]["path"] == ["bookings", "boarding_passes", "boarding_group"]
            and result[0]["operation"] == "added"
        )
        post(f"/sources/1/accept/{first['run_id']}")
        post(f"/sources/1/accept/{second['run_id']}", code=409)
        assert get(f"/sources/1/compare?first={old}&second={first['snapshot_id']}") == result
        assert (
            "boarding_group"
            not in get(f"/sources/1/catalog?snapshot_id={old}")["bookings"]["boarding_passes"]["columns"]
        )
        assert post("/sources/1/diff")["status"] == "equal"
        print(
            "OK  Различие, старый каталог, история, защита от устаревшего принятия и дрейфа структуры",
            flush=True,
        )
        tid = request(
            "POST",
            tpl + "/templates",
            dict(**target, name="Место", source="airlines", changes={"seat_no": "15A"}),
        )["template_id"]
        # Шаблон без новых значений (поиск) не сохраняется, в базе шаблонов только UPDATE.
        request("POST", tpl + "/templates", dict(**target, name="Поиск", source="airlines"), code=422)
        with psycopg.connect(host="127.0.0.1", port=dbport, user="app", dbname="templates_db") as c:
            try:
                c.execute("""INSERT INTO tpl.template(template_name,source_name,schema_name,table_name,sql_text)
                             VALUES ('x','airlines','bookings','seats','SELECT * FROM bookings.seats')""")
                raise AssertionError("SELECT сохранён в базе шаблонов")
            except psycopg.errors.CheckViolation:
                pass
        saved = request("GET", tpl + f"/templates/{tid}")
        assert list(saved["keys"]) == list(target["keys"])
        row = post(endpoint + "record", target)
        assert (
            post(endpoint + "update", {**target, "version": row["version"], "changes": saved["changes"]})[
                "row"
            ]["seat_no"]
            == "15A"
        )
        event = str(uuid4())
        for _ in range(2):
            request("POST", tpl + f"/templates/{tid}/use/{event}")
        assert request("GET", tpl + f"/templates/{tid}")["used_count"] == 1
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(ROOT / "ui.py"), default_timeout=30).run()
        assert not at.exception and any(h.value == "Источники и подключения" for h in at.header)
        for menu in ["Каталог", "Сравнение и история", "Запись по ключу", "Шаблоны"]:
            at.sidebar.radio[0].set_value(menu).run()
            assert not at.exception and not at.error, (menu, at.exception, at.error)
        at.button(key=next(b.key for b in at.button if b.label == "Найти запись")).click().run()
        assert not at.exception and not at.error
        assert any(x.value == "Найденная запись" for x in at.subheader)
        confirm = next(x for x in at.checkbox if x.label == "Подтверждаю изменение этой записи")
        confirm.check().run()
        next(x for x in at.button if x.label == "Сохранить изменения в источнике").click().run()
        assert not at.exception and not at.error
        assert request("GET", tpl + f"/templates/{tid}")["used_count"] == 2
        seats = dict(schema_name="bookings", table="seats", keys={"aircraft_code": "320", "seat_no": "1A"})
        t2 = request(
            "POST", tpl + "/templates",
            dict(**seats, name="Класс места", source="airlines", changes={"fare_conditions": "Economy"}),
        )["template_id"]
        assert request("GET", tpl + f"/templates/{t2}")["changes"] == {"fare_conditions": "Economy"}
        # Выбор шаблона прямо из раздела работы с записью.
        at.sidebar.radio[0].set_value("Запись по ключу").run()
        picker = next(x for x in at.selectbox if x.label == "Шаблон UPDATE")
        assert len(picker.options) == 3 and picker.value == 0
        picker.set_value(t2).run()
        assert not at.error and not at.exception
        assert any(x.value == "320" for x in at.text_input)
        next(x for x in at.text_input if x.label.startswith("seat_no ·")).set_value("2A").run()
        next(b for b in at.button if b.label == "Найти запись").click().run()
        assert any(x.value == "Найденная запись" for x in at.subheader)
        field = next(x for x in at.text_input if x.label == "Новое значение · fare_conditions")
        assert field.value == "Economy"
        assert next(b for b in at.button if b.label == "Сохранить изменения в источнике").disabled
        next(x for x in at.checkbox if x.label == "Подтверждаю изменение этой записи").check().run()
        next(b for b in at.button if b.label == "Сохранить изменения в источнике").click().run()
        assert not at.exception and not at.error
        other = {**seats, "keys": {"aircraft_code": "320", "seat_no": "2A"}}
        assert post(endpoint + "record", other)["row"]["fare_conditions"] == "Economy"
        assert post(endpoint + "record", seats)["row"]["fare_conditions"] == "Business"
        search_template = request("GET", tpl + f"/templates/{t2}")
        assert search_template["used_count"] == 1 and search_template["keys"] == seats["keys"]
        next(x for x in at.text_input if x.label.startswith("seat_no ·")).set_value("1A").run()
        assert not any(b.label == "Сохранить изменения в источнике" for b in at.button)
        next(x for x in at.selectbox if x.label == "Шаблон UPDATE").set_value(tid).run()
        next(b for b in at.button if b.label == "Найти запись").click().run()
        next(x for x in at.text_input if x.label == "Новое значение · seat_no").set_value("16B").run()
        assert next(b for b in at.button if b.label == "Сохранить изменения в источнике").disabled
        next(x for x in at.checkbox if x.label == "Подтверждаю изменение этой записи").check().run()
        next(b for b in at.button if b.label == "Сохранить изменения в источнике").click().run()
        assert not at.exception and not at.error
        assert post(endpoint+"record", target)["row"]["seat_no"] == "16B"
        assert request("GET", tpl + f"/templates/{tid}")["used_count"] == 3
        next(x for x in at.selectbox if x.label == "Шаблон UPDATE").set_value(0).run()
        assert any(x.label == "Таблица или представление" for x in at.selectbox)
        request("DELETE", tpl + f"/templates/{t2}")
        print("OK  Шаблоны и пять разделов интерфейса; открытие шаблона и поиск через UI", flush=True)
        request("DELETE", tpl + f"/templates/{tid}")
        assert request("GET", tpl + "/templates") == []
        with conn(names[0]) as c:
            c.execute("ALTER TABLE bookings.boarding_passes ALTER COLUMN note TYPE varchar(80)")
            c.execute("ALTER TABLE bookings.boarding_passes DROP COLUMN boarding_group")
        report = post("/sources/1/diff")
        events = get("/sources/1/reports/" + str(report["run_id"]))
        assert {(e["operation"], e["path"][-1]) for e in events} == {
            ("changed", "note"),
            ("removed", "boarding_group"),
        }
        with conn(names[1]) as c:
            c.execute("CREATE ROLE limited_test LOGIN")
        config = dict(
            name=profile[1],
            agent=profile[1],
            host="127.0.0.1",
            port=dbport,
            db_name=names[1],
            db_user="limited_test",
            password="fixture-only",
        )
        request("PUT", meta + "/sources/2", config)
        post("/sources/2/diff", code=409)
        failed = get("/sources/2/history")[0]
        assert failed["status"] == "error" and failed["observed_snapshot_id"] is None
        assert get("/sources/2/catalog")["bookings"]["boarding_passes"]
        print(
            "OK  Изменение типа и удаление поля, сбой доступа, сохранность принятого каталога", flush=True
        )
        print("Проверка завершена.", flush=True)


if __name__ == "__main__":
    main()
