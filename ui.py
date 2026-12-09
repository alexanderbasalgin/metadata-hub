import hashlib
import json
import os
from uuid import uuid4

import httpx
import streamlit as st

from app.structure import primary

META = os.getenv("META_URL", "http://metadata:8000")
TPL = os.getenv("TEMPLATE_URL", "http://templates:8000")
PRESETS = {
    "Airlines": ("airlines", 5433, "demo"),
    "Employees": ("employees", 5434, "employees"),
    "AdventureWorks": ("adventureworks", 5435, "Adventureworks"),
}
STATUS = {
    "initial": "Первая загрузка",
    "equal": "Совпадает",
    "different": "Есть изменения",
    "running": "Выполняется",
    "error": "Ошибка",
}
st.set_page_config(page_title="MetaDesk · базы данных", layout="wide")


class Problem(Exception):
    pass


# Запрос к сервису и перевод ошибки в сообщение на экране.
def api(path, method="GET", body=None, service=META, **params):
    try:
        res = httpx.request(
            method,
            service + path,
            trust_env=False,
            json=body,
            params=params,
            timeout=httpx.Timeout(240, connect=8),
        )
    except httpx.HTTPError as exc:
        raise Problem(
            "Сервис не ответил. Проверьте состояние контейнеров. Если выполнялось обновление, перечитайте запись."
        ) from exc
    if res.is_error:
        try:
            msg = res.json()["detail"]
        except (ValueError, KeyError):
            msg = f"Ошибка сервиса ({res.status_code})."
        raise Problem(str(msg))
    return res.json()


def signature(*items):
    return hashlib.sha256(json.dumps(items, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:18]


def rerun(message):
    st.session_state["notice"] = message
    st.rerun()


# Настройки доступа к трём источникам.
def sources_screen(items):
    st.header("Источники и подключения")
    if items:
        st.dataframe(
            [
                {
                    "Источник": s["source_name"],
                    "База": s["db_name"],
                    "Адрес": s["host"],
                    "Порт": s["port"],
                    "Принятая версия": s["current_snapshot_id"],
                }
                for s in items
            ],
            hide_index=True,
        )
    action = st.radio(
        "Подключение", ["Добавить", "Изменить доступ"] if items else ["Добавить"], horizontal=True
    )
    editing = action == "Изменить доступ"
    if editing:
        old = st.selectbox("Сохранённый источник", items, format_func=lambda x: x["source_name"])
        name = old["source_name"]
        agent = old["agent"]
        port = old["port"]
        database = old["db_name"]
        if st.button("Проверить сохранённое подключение"):
            info = api(f"/sources/{old['source_id']}/ping", "POST")
            st.success(f"Подключение установлено: {info['database']}, пользователь {info['username']}.")
    else:
        name = st.selectbox("Профиль подключения", list(PRESETS))
        agent, port, database = PRESETS[name]
        old = {}
    with st.form("configure_" + action + name):
        label = st.text_input("Название источника", name, disabled=editing, max_chars=63)
        host = st.text_input(
            "Адрес со стороны Docker", old.get("host", "host.docker.internal"), disabled=editing
        )
        port = st.number_input("Опубликованный порт источника", 1, 65535, int(port), disabled=editing)
        database = st.text_input("Имя базы в PostgreSQL", database, disabled=editing)
        username = st.text_input("Пользователь PostgreSQL", old.get("db_user", "postgres"))
        pw = st.text_input(
            "Пароль" + (" (пустое поле сохраняет текущий)" if editing else ""), type="password"
        )
        submit = st.form_submit_button("Проверить и сохранить", type="primary")
    if submit:
        payload = dict(
            name=label.strip(),
            agent=agent,
            host=host.strip(),
            port=port,
            db_name=database.strip(),
            db_user=username.strip(),
            password=pw,
        )
        api(
            "/sources/" + str(old["source_id"]) if editing else "/sources",
            "PUT" if editing else "POST",
            payload,
        )
        rerun("Подключение проверено и сохранено.")


def changes_view(rows):
    if not rows:
        st.info("Список отличий пуст.")
        return
    label = {"added": "Добавлено", "removed": "Удалено", "changed": "Изменено"}
    st.dataframe(
        [
            {
                "Изменение": label[r["operation"]],
                "Объект": r["kind"],
                "Путь": " → ".join(r["path"]),
                "Было": json.dumps(r["old"], ensure_ascii=False) if r["old"] is not None else "—",
                "Стало": json.dumps(r["new"], ensure_ascii=False) if r["new"] is not None else "—",
            }
            for r in rows
        ],
        hide_index=True,
        width="stretch",
    )


# Сравнение запускается отдельно для каждой базы.
def diff_screen(s, items):
    sid = s["source_id"]
    base = f"/sources/{sid}"
    st.header("Сравнение и история")
    a, b = st.columns(2)
    if a.button("Сравнить выбранный источник", type="primary"):
        with st.spinner("Читаем структуру и сравниваем снимки…"):
            r = api(base + "/diff", "POST")
        st.success(f"Проверка № {r['run_id']}. {STATUS[r['status']]}. Отличий: {r['count']}.")
    if b.button("Сравнить все источники"):
        for source in items:
            try:
                r = api(f"/sources/{source['source_id']}/diff", "POST")
                st.write(f"{source['source_name']} — {STATUS[r['status']]}, отличий: {r['count']}")
            except Problem as exc:
                st.error(f"{source['source_name']} — {exc}")
    runs = api(base + "/history")
    if not runs:
        st.info("Нажмите «Сравнить выбранный источник», чтобы получить первый снимок.")
        return
    st.subheader("Проверки")
    st.dataframe(
        [
            {
                "Проверка": r["run_id"],
                "Начало": r["started_at"],
                "Статус": STATUS[r["status"]],
                "Старая версия": r["base_snapshot_id"],
                "Новая": r["observed_snapshot_id"],
                "Принята": r["accepted_at"],
            }
            for r in runs
        ],
        hide_index=True,
    )
    run = st.selectbox(
        "Отчёт проверки", runs, format_func=lambda r: f"№ {r['run_id']} · {STATUS[r['status']]}"
    )
    if run["status"] == "error":
        st.error(run["error_code"])
    elif run["status"] == "initial":
        st.info("Это первое наблюдение. Его можно принять как исходную версию каталога.")
    elif run["status"] != "running":
        changes_view(api(base + f"/reports/{run['run_id']}"))
    eligible = (
        run["status"] in ("initial", "different") and run["base_snapshot_id"] == s["current_snapshot_id"]
    )
    if eligible and st.button("Принять этот снимок", type="primary"):
        r = api(base + f"/accept/{run['run_id']}", "POST")
        rerun(f"Принята версия № {r['snapshot_id']}.")
    snaps = [r["observed_snapshot_id"] for r in runs if r["observed_snapshot_id"] is not None]
    if len(snaps) > 1:
        with st.expander("Сравнить две сохранённые версии"):
            left, right = st.columns(2)
            fr = left.selectbox("Было", snaps, index=1)
            to = right.selectbox("Стало", snaps)
            if st.button("Сопоставить версии"):
                changes_view(api(base + "/compare", first=fr, second=to))


def choose_table(cat, prefix):
    sch = st.selectbox("Схема", list(cat), key=prefix + "schema")
    if sch is None or not cat[sch]:
        st.info("В этой схеме нет таблиц.")
        st.stop()
    table = st.selectbox("Таблица или представление", list(cat[sch]), key=prefix + sch + "table")
    return sch, table, cat[sch][table]


# Структуру берём из выбранного снимка.
def catalog_screen(s):
    sid = s["source_id"]
    base = f"/sources/{sid}"
    st.header("Каталог")
    history = api(base + "/history")
    options = [r["observed_snapshot_id"] for r in history if r["observed_snapshot_id"]]
    if not options:
        st.info("Сначала выполните сравнение в разделе «Сравнение и история».")
        return
    snap = st.selectbox(
        "Версия каталога",
        options,
        index=options.index(s["current_snapshot_id"]) if s["current_snapshot_id"] in options else 0,
        format_func=lambda i: f"№ {i}" + (" · принятая" if i == s["current_snapshot_id"] else ""),
    )
    cat = api(base + "/catalog", snapshot_id=snap)
    sch, t, tab = choose_table(cat, f"cat{sid}")
    st.subheader("Колонки")
    st.dataframe(
        [
            {"Поле": n, "Позиция": a["pos"], "Тип": a["type"], "Допускает NULL": a["nullable"]}
            for n, a in tab["columns"].items()
        ],
        hide_index=True,
    )
    st.subheader("Ключи и связи")
    if not tab["keys"]:
        st.caption("Ограничений PK, FK и UNIQUE для этого объекта нет.")
    for k in tab["keys"]:
        st.text(k["type"] + " · " + k["name"] + "   (" + ", ".join(k["columns"]) + ")")
        if "target" in k:
            st.text(
                "   "
                + "  /  ".join(
                    f"{n} → {'.'.join(k['target'][:2])}.{ref}" for n, ref in zip(k["columns"], k["refs"])
                )
            )
    if snap == s["current_snapshot_id"] and st.button("Прочитать до 50 строк из источника"):
        st.dataframe(
            api(base + "/data/preview", "POST", dict(schema_name=sch, table=t))["rows"], hide_index=True
        )


# Сохранение шаблона не изменяет строку в источнике.
def save_template(source, sch, t, keys, changes, op, uid):
    with st.expander("Сохранить " + ("поиск" if op == "SELECT" else "изменение") + " как шаблон"):
        with st.form("save" + uid + op):
            name = st.text_input("Название шаблона", key="name" + uid + op, max_chars=120)
            save = st.form_submit_button("Сохранить шаблон")
        if save:
            if not name.strip():
                raise Problem("Укажите название шаблона.")
            api(
                "/templates",
                "POST",
                dict(
                    name=name.strip(),
                    source=source,
                    schema_name=sch,
                    table=t,
                    operation=op,
                    keys=keys,
                    changes=changes,
                ),
                service=TPL,
            )
            rerun("Шаблон сохранён и доступен в списке для этого источника.")


def account_use(template):
    if template:
        st.session_state.setdefault("usage_queue", []).append((template["template_id"], str(uuid4())))


# Одна форма для ручного ввода и повторения шаблона.
def record_screen(s, template=None):
    sid = s["source_id"]
    base = f"/sources/{sid}"
    cat = api(base + "/catalog")
    if template is None:
        st.header("Запись по ключу")
        # Список ограничен выбранной базой; таблицу подставит сам шаблон.
        try:
            available = api("/templates", service=TPL)
        except Problem as exc:
            st.warning(f"Список шаблонов недоступен. Можно ввести ключ вручную. {exc}")
            available = []
        labels = {0: "Ввести вручную"}
        for item in available:
            if item["source_name"] == s["source_name"]:
                operation = "поиск" if item["template_type"] == "SELECT" else "обновление"
                labels[item["template_id"]] = (
                    f"{item['template_name']} · {operation} · {item['schema_name']}.{item['table_name']}"
                )
        selected = st.selectbox("Шаблон операции", list(labels), format_func=labels.get,
                                key=f"record_template_{sid}")
        if selected:
            template = api(f"/templates/{selected}", service=TPL)
    if template:
        sch, t = template["schema_name"], template["table_name"]
        tab = cat.get(sch, {}).get(t)
        if not tab:
            raise Problem("Таблица из шаблона отсутствует в принятой версии.")
        st.write(f"Источник: {s['source_name']}   ·   Таблица: {sch}.{t}")
    else:
        sch, t, tab = choose_table(cat, f"rec{sid}")
    pk = primary(tab)
    if tab["type"] != "BASE TABLE" or not pk:
        st.info("Для поиска и изменения по ключу выберите таблицу с первичным ключом.")
        return
    defaults = template["keys"] if template else {}
    new_values = template["changes"] if template else {}
    editable = [n for n, c in tab["columns"].items() if n not in pk and c["writable"]]
    if template and (list(defaults) != pk or not set(new_values) <= set(editable)):
        raise Problem("Состав ключа или изменяемые поля шаблона устарели.")
    uid = signature(sid, sch, t, s["current_snapshot_id"], template["template_id"] if template else 0)
    st.caption("Первичный ключ: " + " + ".join(pk))
    # По одному полю ввода на каждую колонку ключа.
    keys = {
        n: st.text_input(
            n + " · " + tab["columns"][n]["type"], value=defaults.get(n, ""), key=uid + "key" + n
        )
        for n in pk
    }
    target = dict(schema_name=sch, table=t, keys=keys)
    lookup = signature(uid, keys)
    if st.button("Найти запись", key=uid + "find", type="primary"):
        st.session_state.pop("found", None)
        row = api(base + "/data/record", "POST", target)
        st.session_state["found"] = (lookup, row)
        if template and template["template_type"] == "SELECT":
            account_use(template)
    # Показываем только результат для введённого сейчас ключа.
    found = st.session_state.get("found")
    if not found or found[0] != lookup:
        return
    record = found[1]
    st.subheader("Найденная запись")
    st.dataframe([record["row"]], hide_index=True, width="stretch")
    if not template:
        save_template(s["source_name"], sch, t, keys, {}, "SELECT", uid)
    if not editable:
        st.info("В этой таблице нет доступных для изменения полей вне первичного ключа.")
        return
    st.subheader("Изменить найденную запись")
    # Для изменения запоминаем версию прочитанной строки.
    editid = signature(lookup, record["version"])
    initial_fields = list(new_values) or (editable if len(editable) == 1 else [])
    fields = st.multiselect("Изменяемые поля", editable, default=initial_fields, key=editid + "fields")
    changes = {}
    for n in fields:
        original = new_values.get(n, record["row"][n])
        null = tab["columns"][n]["nullable"] and st.checkbox(
            "Записать NULL в " + n, value=original is None, key=editid + "null" + n
        )
        changes[n] = (
            None
            if null
            else st.text_input(
                "Новое значение · " + n,
                value=original if original is not None else "",
                key=editid + "v" + n,
            )
        )
    if not changes:
        return
    if not template or template["template_type"] == "SELECT":
        save_template(s["source_name"], sch, t, keys, changes, "UPDATE", uid)
    st.dataframe(
        [{"Поле": n, "Было": record["row"][n], "Стало": v} for n, v in changes.items()], hide_index=True
    )
    # Запрос UPDATE отправляется после подтверждения.
    confirm = st.checkbox("Подтверждаю изменение этой записи", key=signature(editid, changes))
    if st.button("Сохранить изменения в источнике", key=editid + "apply", disabled=not confirm):
        updated = api(
            base + "/data/update", "POST", {**target, "changes": changes, "version": record["version"]}
        )
        st.session_state["found"] = (lookup, updated)
        if template and template["template_type"] == "UPDATE":
            account_use(template)
        rerun("Обновлена одна запись. Ниже показаны новые значения.")


# Здесь можно открыть операцию или удалить шаблон.
def templates_screen(items):
    st.header("Шаблоны")
    options = api("/templates", service=TPL)
    if not options:
        st.info("Шаблоны сохраняются из раздела «Запись по ключу» после успешного поиска.")
        return
    chosen = st.selectbox(
        "Сохранённая операция",
        options,
        format_func=lambda t: f"{t['template_name']} · {t['template_type']}",
    )
    tid = chosen["template_id"]
    t = api(f"/templates/{tid}", service=TPL)
    st.code(t["sql_text"], language="sql")
    st.caption(f"Успешных запусков: {t['used_count']}")
    with st.expander("Удалить шаблон"):
        if st.button("Подтвердить удаление шаблона", key=f"delete{tid}"):
            api(f"/templates/{tid}", "DELETE", service=TPL)
            rerun("Шаблон удалён.")
    source = next((i for i in items if i["source_name"] == t["source_name"]), None)
    if not source:
        raise Problem("Источник шаблона отсутствует.")
    record_screen(source, t)


# Выбор раздела в боковом меню.
def main():
    st.sidebar.title("MetaDesk")
    menu = st.sidebar.radio(
        "Раздел", ["Источники", "Каталог", "Сравнение и история", "Запись по ключу", "Шаблоны"]
    )
    items = api("/sources")
    if info := st.session_state.pop("notice", None):
        st.success(info)
    if menu == "Источники":
        sources_screen(items)
    elif menu == "Шаблоны":
        templates_screen(items)
    elif not items:
        st.info("Сначала добавьте подключение в разделе «Источники».")
    else:
        s = st.sidebar.selectbox("Источник", items, format_func=lambda x: x["source_name"])
        if menu == "Каталог":
            catalog_screen(s)
        elif menu == "Сравнение и история":
            diff_screen(s, items)
        else:
            record_screen(s)
    for tid, event in list(st.session_state.get("usage_queue", [])):
        try:
            api(f"/templates/{tid}/use/{event}", "POST", service=TPL)
            st.session_state["usage_queue"].remove((tid, event))
        except Problem:
            st.warning("Операция выполнена. Учёт использования шаблона будет повторён в этой сессии.")
            break


try:
    main()
except Problem as exc:
    st.error(str(exc))
