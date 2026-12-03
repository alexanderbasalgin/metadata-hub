"""Сквозная проверка приложения на живых БД. Данные источников не меняет.

Вставки выполняются в режиме проверки (с откатом) или заведомо отклоняются БД.
Сверка проверяется так: в хранилище портятся два объекта, сверка должна их найти, применение исправить.
Созданные шаблоны и их запуски в конце удаляются.
Запуск в Docker: docker compose run --rm app python selftest.py
"""
import re
import sys

from mhub.web import create_app

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'OK' if ok else 'СБОЙ'}] {name}" + (f": {detail}" if detail else ""), flush=True)


def text(resp):
    return resp.get_data(as_text=True)


def main():
    app = create_app()
    svc = app.extensions["mhub"]
    catalog, executor, templates = svc["catalog"], svc["executor"], svc["templates"]
    client = app.test_client()
    made_templates = []

    print("== Каталог: загрузка и сверка")
    for s in catalog.sources():
        if not s["loaded"]:
            catalog.load(s["code"])
            check(f"{s['code']}: загружен в хранилище", True)
        run_id, items = catalog.check(s["code"])
        check(f"{s['code']}: хранилище совпадает с источником", not items, f"отличий {len(items)}" + (f", первое {items[0]}" if items else ""))

    info = catalog.describe("tpch", "tpch", "lineitem")
    fks = [k for k in info.by_type("FOREIGN KEY") if "l_partkey" in k.columns]
    check("TPC-H: l_partkey входит в два FK", len(fks) == 2, "; ".join(k.describe() for k in fks))
    info = catalog.describe("lego", "lego", "inventory_parts")
    check("LEGO: составной PK inventory_parts из четырёх колонок", info.primary_key == ["inventory_id", "part_num", "color_id", "is_spare"],
          ", ".join(info.primary_key or []))
    info = catalog.describe("f1", "f1", "lap")
    uq = [k.columns for k in info.by_type("UNIQUE") if len(k.columns) > 1]
    check("Формула-1: составной UNIQUE круга (участие, номер)", ["session_entry_id", "number"] in uq, str(uq))

    print("== Экраны")
    for url in ("/browse", "/templates", "/sync"):
        check(f"GET {url}", client.get(url).status_code == 200)
    for src, sc, tb in (("lego", "lego", "inventory_parts"), ("f1", "f1", "lap"), ("tpch", "tpch", "lineitem")):
        r = client.get(f"/browse/{src}/{sc}/{tb}")
        check(f"просмотр {src} {sc}.{tb}", r.status_code == 200 and "Страница 1" in text(r) and "Вперёд" in text(r))
        r = client.get(f"/insert/{src}/{sc}/{tb}")
        check(f"форма INSERT {src} {sc}.{tb}", r.status_code == 200 and "Вставить" in text(r))
    r = client.get("/browse/tpch/tpch/lineitem?fc0=l_partkey&fo0=%3D&fv0=5&fc1=l_shipdate&fo1=%3E%3D&fv1=1995-01-01&sort=l_shipdate&desc=1")
    check("фильтр и сортировка", r.status_code == 200 and "WHERE" in text(r) and "Строк нет" not in text(r))
    r = client.get("/browse/tpch/tpch/region?page=2")
    check("вторая страница пустой выборки", r.status_code == 200 and "Строк нет" in text(r))
    r = client.get("/browse/tpch/tpch/lineitem?fc0=l_partkey&fo0=%3D&fv0=abc")
    check("неверное значение фильтра отклонено", "нужно целое число" in text(r))
    r = client.get("/browse/tpch/tpch/region?fc0=r_name%3B+DROP+TABLE+x&fo0=%3D&fv0=1")
    check("чужое имя колонки отклонено", "нет в таблице" in text(r))
    r = client.get("/browse/tpch/tpch/region?fc0=r_name&fo0=LIKE&fv0=%27%3B+DROP+TABLE+tpch.region%3B+--")
    check("инъекция в значение уходит параметром", r.status_code == 200 and "Строк нет" in text(r))
    r = client.get("/browse/tpch/tpch/no_such_table")
    check("неизвестная таблица", "нет в каталоге" in text(r))

    print("== Форма INSERT (без изменения данных)")
    nation = {"m:n_nationkey": "value", "v:n_nationkey": "777", "m:n_name": "value", "v:n_name": "Selftest",
              "m:n_regionkey": "value", "v:n_regionkey": "1", "m:n_comment": "null"}
    r = client.post("/insert/tpch/tpch/nation", data=dict(nation, action="check"))
    check("проверка вставки tpch.nation проходит", "Проверка прошла" in text(r) and "Selftest" in text(r))
    _, _, res = executor.select("tpch", "tpch", "nation", [("n_nationkey", "=", "777")])
    check("после проверки строки в БД нет", res.rowcount == 0)
    r = client.post("/insert/tpch/tpch/nation", data=dict(nation, **{"v:n_nationkey": "1"}, action="insert"))
    check("повтор PK: понятная ошибка", "уже есть" in text(r) and "nation_pkey" in text(r))
    r = client.post("/insert/tpch/tpch/nation", data=dict(nation, **{"v:n_regionkey": "999"}, action="insert"))
    check("нет родителя FK: понятная ошибка", "нет строки в tpch.region" in text(r))
    line = {f"v:{k}": v for k, v in dict(l_orderkey="1", l_partkey="1", l_suppkey="1", l_linenumber="99", l_quantity="1",
            l_extendedprice="1", l_discount="0", l_tax="0", l_returnflag="N", l_linestatus="O", l_shipdate="2026-01-01",
            l_commitdate="2026-01-01", l_receiptdate="2026-01-01", l_shipinstruct="x", l_shipmode="AIR", l_comment="t").items()}
    line.update({k.replace("v:", "m:"): "value" for k in list(line)})
    r = client.post("/insert/tpch/tpch/lineitem", data=dict(line, action="insert"))
    check("составной FK: названы обе колонки", "(ps_partkey, ps_suppkey)" in text(r) and "(1, 1)" in text(r))
    r = client.post("/insert/tpch/tpch/nation", data={"m:n_nationkey": "value", "v:n_nationkey": "x", "m:n_name": "value",
                                                      "v:n_name": "y" * 30, "action": "insert"})
    t = text(r)
    check("ошибки по полям до обращения к БД", "нужно целое число" in t and "не больше 25 символов" in t and "обязательное поле" in t)
    r = client.post("/insert/f1/f1/base_team", data={"m:id": "default", "m:api_id": "value", "v:api_id": "selftest",
                                                   "m:name": "value", "v:name": "Selftest", "action": "check"})
    check("Формула-1: identity по умолчанию заполняет БД", "Проверка прошла" in text(r) and "Selftest" in text(r))

    print("== Форма INSERT: LEGO и Формула-1")
    _, _, res = executor.select("lego", "lego", "inventory_parts", [])
    row = dict(zip(res.columns, res.rows[0]))
    part = {"m:inventory_id": "value", "v:inventory_id": str(row["inventory_id"]), "m:part_num": "value", "v:part_num": row["part_num"],
            "m:color_id": "value", "v:color_id": str(row["color_id"]), "m:is_spare": "value", "v:is_spare": str(row["is_spare"]).lower(),
            "m:quantity": "value", "v:quantity": "1", "m:img_url": "null"}
    r = client.post("/insert/lego/lego/inventory_parts", data=dict(part, action="insert"))
    check("LEGO: повтор составного PK, названы все четыре колонки", "уже есть" in text(r) and "(inventory_id, part_num, color_id, is_spare)" in text(r))
    r = client.post("/insert/lego/lego/inventory_parts", data=dict(part, **{"v:color_id": "999999"}, action="insert"))
    check("LEGO: нет цвета, понятная ошибка FK", "нет строки в lego.colors" in text(r))
    r = client.post("/insert/lego/lego/inventory_parts", data=dict(part, **{"v:part_num": "selftest", "v:quantity": "0"}, action="insert"))
    check("LEGO: CHECK quantity > 0", "нарушено ограничение" in text(r) and "quantity" in text(r))
    _, _, res = executor.select("f1", "f1", "lap", [("number", "=", "1")])
    lap = dict(zip(res.columns, res.rows[0]))
    r = client.get(f"/browse/f1/f1/lap?fc0=session_entry_id&fo0=%3D&fv0={lap['session_entry_id']}&sort=number")
    check("Формула-1: круги одного участия с фильтром", r.status_code == 200 and "Строк нет" not in text(r))
    new_lap = {"m:id": "default", "m:session_entry_id": "value", "v:session_entry_id": str(lap["session_entry_id"]),
               "m:api_id": "value", "v:api_id": "selftest_lap", "m:number": "value", "v:number": "1",
               "m:time": "value", "v:time": "00:01:20.5", "m:is_entry_fastest_lap": "default", "m:is_deleted": "default"}
    r = client.post("/insert/f1/f1/lap", data=dict(new_lap, action="insert"))
    check("Формула-1: повтор составного UNIQUE (участие, номер круга)", "уже есть" in text(r) and "(session_entry_id, number)" in text(r))
    r = client.post("/insert/f1/f1/lap", data=dict(new_lap, **{"v:number": "999"}, action="check"))
    check("Формула-1: interval и identity, проверка вставки проходит", "Проверка прошла" in text(r) and "selftest_lap" in text(r))

    print("== Шаблоны")
    r = client.get("/browse/tpch/tpch/lineitem?fc0=l_partkey&fo0=%3D&fv0=5")
    m = re.search(r'name="sql" value="([^"]*)".*?name="params" value="([^"]*)"', text(r), re.S)
    import html
    sql, params = html.unescape(m.group(1)), html.unescape(m.group(2))
    r = client.post("/templates/new", data=dict(name="selftest select", kind="SELECT", source="tpch", schema="tpch",
                                                table="lineitem", sql=sql, params=params), follow_redirects=True)
    tid = re.search(r"/templates/(\d+)/delete", text(r))
    check("шаблон SELECT сохранён с экрана просмотра", tid is not None)
    if tid:
        tid = int(tid.group(1)); made_templates.append(tid)
        r = client.post(f"/templates/{tid}", data={"p1": "5"})
        check("запуск SELECT с сохранённым параметром", "строк" in text(r) and "OK" in text(r))
        r = client.post(f"/templates/{tid}", data={"p1": "abc"})
        check("неверный параметр: запуск FAILED с причиной", "нужно целое число" in text(r))
    r = client.post("/templates/new", data=dict(name="selftest select", kind="SELECT", source="tpch", schema="tpch",
                                                table="lineitem", sql=sql, params=params), follow_redirects=True)
    check("повтор имени шаблона отклонён", "уже есть" in text(r))
    r = client.post("/insert/tpch/tpch/nation", data=dict(nation, **{"v:n_nationkey": "1"}, action="template", tpl_name="selftest insert"),
                    follow_redirects=True)
    tid2 = re.search(r"/templates/(\d+)/delete", text(r))
    check("шаблон INSERT сохранён с формы", tid2 is not None)
    if tid2:
        tid2 = int(tid2.group(1)); made_templates.append(tid2)
        r = client.post(f"/templates/{tid2}", data={"p1": "1", "p2": "Selftest", "p3": "1", "n4": "on"})
        check("запуск INSERT: повтор PK отклонён БД, история FAILED", "уже есть" in text(r) and "FAILED" in text(r))
    bad = templates.save
    for name, kind, q, expect in (("selftest bad1", "SELECT", "SELECT 1; DELETE FROM tpch.region", "одну команду"),
                                  ("selftest bad2", "SELECT", "DELETE FROM tpch.region", "начинаться с SELECT")):
        try:
            made_templates.append(bad(name, kind, "tpch", "tpch", "region", q, []))
            check(f"опасный шаблон отклонён: {q}", False)
        except Exception as e:
            check(f"опасный шаблон отклонён: {q}", expect in str(e), str(e))
    # SELECT-шаблон исполняется в транзакции READ ONLY, даже если текст изменили в БД
    with templates._db() as cur:
        cur.execute("""INSERT INTO tpl.template (template_name, template_kind, source_code, schema_name, table_name, sql_text)
                       VALUES ('selftest ro', 'SELECT', 'tpch', 'tpch', 'region', 'SELECT lo_create(0)') RETURNING template_id""")
        made_templates.append(cur.fetchone()[0])
    try:
        templates.run(made_templates[-1])
        check("SELECT-шаблон не может писать", False)
    except Exception as e:
        check("SELECT-шаблон не может писать (READ ONLY)", "только для чтения" in str(e), str(e)[:100])

    print("== Сверка: порча хранилища находится и исправляется")
    with catalog._db() as cur:
        cur.execute("""UPDATE meta.db_column c SET char_max_length = char_max_length + 1 FROM meta.db_table t
                       WHERE t.table_id = c.table_id AND t.table_name = 'region' AND c.column_name = 'r_comment'""")
        cur.execute("""DELETE FROM meta.db_constraint k USING meta.db_table t WHERE t.table_id = k.table_id
                       AND t.table_name = 'nation' AND k.constraint_type = 'FOREIGN KEY'""")
    catalog._cache.clear()
    r = client.post("/sync/tpch/check", follow_redirects=True)
    t = text(r)
    check("сверка нашла оба отличия", "DIFF" in t and "tpch.region.r_comment" in t and "tpch.nation.nation_n_regionkey_fkey" in t)
    run_id = int(re.search(r"/sync/run/(\d+)/apply", t).group(1))
    r = client.post(f"/sync/run/{run_id}/apply", follow_redirects=True)
    check("отличия применены", "Отличия применены" in text(r), re.sub(r"\s+", " ", re.search(r'flash[^>]*>([^<]*)', text(r)).group(1)))
    _, items = catalog.check("tpch")
    check("повторная сверка: одинаково", not items)
    r = client.post(f"/sync/run/{run_id}/apply", follow_redirects=True)
    check("повторное применение отклонено", "только сверку с найденными отличиями" in text(r) or "заново" in text(r))

    print("== Уборка")
    with templates._db() as cur:
        cur.execute("DELETE FROM tpl.template_run WHERE template_id = ANY(%s)", (made_templates,))
        cur.execute("DELETE FROM tpl.template WHERE template_id = ANY(%s)", (made_templates,))
    check("тестовые шаблоны и их запуски удалены", True, str(made_templates))

    print(f"== ИТОГ: успешно {sum(results)}, сбоев {len(results) - sum(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
