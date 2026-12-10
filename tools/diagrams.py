"""Строит ER-диаграммы хранилища и базы шаблонов, функциональную схему и схемы двух функций
(сравнение структуры и UPDATE по ключу) в SVG, PNG и .drawio (оформление в стиле draw.io: цветные блоки, БД цилиндрами, таблицы с сеткой).

Таблицы и колонки берутся из docs/diagrams/schema.json (каталог PostgreSQL после sql/meta.sql
и sql/templates.sql), координаты и связи заданы здесь.
Запуск: python tools/diagrams.py (нужен пакет cairosvg)
"""
import json
from html import escape
from pathlib import Path
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "diagrams"
SCHEMA = json.loads((OUT / "schema.json").read_text(encoding="utf-8"))
HEAD, ROW = 28, 20
ST = dict(ink="#1A1A1A", muted="#555555", nullable="#8C8C8C", key="#23446F", line="#333333", panel="#FFFFFF",
          ground="#FFFFFF", none="none", shadow="#000000", grid="#C5D3E8",
          tbl_head="#DAE8FC", tbl_edge="#6C8EBF", tbl_row="#F2F6FC",
          acc_head="#FFE6CC", acc_edge="#D79B00", acc_row="#FFF7EC", accent="#C25E00",
          module_fill="#DAE8FC", module_edge="#6C8EBF", agent_fill="#D5E8D4", agent_edge="#82B366",
          store_fill="#FFF2CC", store_edge="#D6B656", ghost_edge="#999999",
          group_fill="#F8F8F8", group_edge="#9E9E9E", group_ink="#333333")

class Fig:
    def __init__(self, name, w, h, label):
        self.name, self.w, self.h, self.label = name, w, h, label
        self.tables, self.boxes, self.edges, self.notes = [], [], [], []
    def table(self, schema, name, x, y, w=250, accent=False):
        rows = SCHEMA[schema][name]
        t = dict(id=name, title=f"{schema}.{name}", x=x, y=y, w=w, h=HEAD + ROW * len(rows), rows=rows, accent=accent)
        self.tables.append(t); return t
    def box(self, id, x, y, w, h, title, lines=(), kind="module"):
        b = dict(id=id, x=x, y=y, w=w, h=h, title=title, lines=list(lines), kind=kind)
        self.boxes.append(b); return b
    def edge(self, a, b, pts, label=None, at=None, start=None, end="many", dashed=False, accent=False):
        self.edges.append(dict(a=a, b=b, pts=pts, label=label, at=at, start=start, end=end, dashed=dashed, accent=accent))

def rowy(t, i):
    return t["y"] + HEAD + ROW * i + ROW // 2

def links(f):
    def h(a, ai, b, bi, label, start="one", end="many", m=None, at=None):
        x1, x2 = a["x"] + a["w"], b["x"]; m = m or (x1 + x2) // 2
        y1, y2 = rowy(a, ai), rowy(b, bi)
        at = at or ((m, (y1 + y2) // 2) if "\n" in label else (m, min(y1, y2) - 15))
        f.edge(a["id"], b["id"], [(x1, y1), (m, y1), (m, y2), (x2, y2)], label, at, start, end)
    def v(a, b, x, label, start="one", end="many", at=None):
        y1, y2 = a["y"] + a["h"], b["y"]
        f.edge(a["id"], b["id"], [(x, y1), (x, y2)], label, at or (x, (y1 + y2) // 2), start, end)
    return h, v

# ---------- описание диаграмм
def er_meta():
    f = Fig("er-meta", 1840, 600, "ER-диаграмма базы данных метаданных")
    X = (20, 400, 730, 1090, 1440)
    W = 270
    so = f.table("meta_v2", "source", X[0], 20, W)
    ss = f.table("meta_v2", "schema_snapshot", X[1], 20, W)
    sc = f.table("meta_v2", "db_schema", X[2], 20, W)
    tb = f.table("meta_v2", "db_table", X[3], 20, W)
    co = f.table("meta_v2", "db_column", X[4], 20, W)
    cr = f.table("meta_v2", "source_credential", X[0], 340, W)
    dr = f.table("meta_v2", "diff_run", X[1], 340, W)
    dc = f.table("meta_v2", "diff_change", X[2], 340, W)
    cn = f.table("meta_v2", "db_constraint", X[3], 340, W)
    cc = f.table("meta_v2", "constraint_column", X[4], 340, W, accent=True)
    h, v = links(f)
    h(so, 0, ss, 1, "снимки", m=330, at=(335, 40))
    f.edge("source", "schema_snapshot", [(X[0] + W, rowy(so, 6)), (450, rowy(so, 6)), (450, ss["y"] + ss["h"])],
           "текущая версия", (360, rowy(so, 6) - 14), "opt", "opt")
    h(ss, 0, sc, 1, "схемы"); h(sc, 0, tb, 2, "таблицы"); h(tb, 0, co, 1, "колонки")
    v(tb, cn, X[3] + 70, "ключи\nтаблицы")
    f.edge("db_constraint", "db_constraint", [(X[3], rowy(cn, 6)), (X[3] - 45, rowy(cn, 6)), (X[3] - 45, rowy(cn, 0)), (X[3], rowy(cn, 0))],
           "цель\nFK", (X[3] - 45, rowy(cn, 3)), "many", "opt")
    h(cn, 0, cc, 0, "состав\nключа")
    v(co, cc, X[4] + 70, "колонка\nключа")
    r = X[4] + W
    f.edge("constraint_column", "constraint_column", [(r, rowy(cc, 5)), (r + 50, rowy(cc, 5)), (r + 50, rowy(cc, 2)), (r, rowy(cc, 2))],
           "колонка\nцелевого\nключа", (r + 50, rowy(cc, 3) + 10), "many", "opt")
    v(so, cr, 100, "пароль\n(зашифрован)", "one", "opt")
    f.edge("source", "diff_run", [(230, so["y"] + so["h"]), (230, 290), (350, 290), (350, rowy(dr, 1)), (X[1], rowy(dr, 1))],
           "проверки", (290, 290), "one", "many")
    v(ss, dr, 560, "исходный", "opt"); v(ss, dr, 630, "новый", "opt", at=(645, 280))
    h(dr, 0, dc, 1, "отличия")
    f.notes.append((20, 585, "PK первичный ключ  ·  FK внешний ключ  ·  UQ входит в UNIQUE  ·  серым: допускает NULL  ·  две черты: ровно один  ·  кольцо с чертой: ноль или один  ·  вилка: много"))
    return f

def er_tpl():
    f = Fig("er-templates", 1080, 360, "ER-диаграмма базы данных шаблонов")
    t = f.table("tpl", "template", 380, 20, 280)
    k = f.table("tpl", "template_key_value", 800, 20, 260)
    s = f.table("tpl", "template_set_value", 800, 150, 260)
    e = f.table("tpl", "execution", 800, 260, 260)
    f.box("meta", 20, 58, 240, 110, "База данных метаданных", ["другая БД: source.source_name,", "принятый снимок таблицы"], "ghost")
    y0 = rowy(t, 0)
    f.edge("template", "template_key_value", [(660, y0), (730, y0), (730, rowy(k, 0)), (800, rowy(k, 0))], "значения\nключа", (730, 85), "one", "many")
    f.edge("template", "template_set_value", [(660, y0), (730, y0), (730, rowy(s, 0)), (800, rowy(s, 0))], "новые\nзначения", (730, 205), "one", "many")
    f.edge("template", "execution", [(660, y0), (730, y0), (730, rowy(e, 1)), (800, rowy(e, 1))], "запуски", (730, 290), "one", "many")
    y = rowy(t, 2)
    f.edge("template", "meta", [(380, y), (260, y)], "сверка по именам,\nбез FK", (320, y - 22), None, "arrow", dashed=True)
    f.notes.append((20, 345, "PK первичный ключ  ·  FK внешний ключ  ·  UQ входит в UNIQUE  ·  серым: допускает NULL  ·  CHECK: sql_text начинается с UPDATE"))
    return f

def functional():
    f = Fig("functional", 1290, 740, "Функциональная схема")
    ix, iw = 36, 180
    f.box("ui", 20, 30, 212, 540, "Интерфейс", ["ui.py, Streamlit"], "group")
    scr = (("ui_tpl", 80, "Шаблоны UPDATE", "открыть, удалить"), ("ui_src", 190, "Источники", "подключение и доступ"),
           ("ui_cat", 280, "Каталог", "структура из снимка"), ("ui_diff", 370, "Сравнение и история", "diff, принять снимок"),
           ("ui_rec", 460, "Запись по ключу", "поиск и UPDATE"))
    for i, y, t, l in scr:
        f.box(i, ix, y, iw, 70, t, [l], "screen")
    mx, mw = 370, 260
    f.box("tpl", mx, 60, mw, 100, "Сервис шаблонов", ["templates.py: хранит только UPDATE,", "ключ и новые значения,", "учёт запусков"])
    f.box("meta", mx, 190, mw, 340, "Сервис метаданных", ["meta.py, structure.py, repository.py", "", "источники и доступ", "(пароль зашифрован)", "",
                                                          "сбор снимка структуры,", "сравнение снимков (diff),", "принятие версии, история", "",
                                                          "каталог: только принятый", "снимок из хранилища", "", "передаёт агенту поиск", "и UPDATE по ключу"])
    f.box("tpldb", 790, 60, 210, 100, "БД шаблонов", ["templates_db, схема tpl,", "свой контейнер"], "store")
    f.box("metadb", mx, 620, mw, 80, "БД метаданных", ["meta_db, схема meta_v2,", "свой контейнер"], "store")
    f.box("agents", 790, 190, 210, 420, "Агенты источников", ["по одному на БД из sources.json"], "group")
    names = (("Airlines", "2,29 млн записей"), ("Employees", "3,92 млн записей"), ("AdventureWorks", "759 тыс. записей"))
    for i, (n, c) in enumerate(names):
        y = 250 + i * 85
        f.box(f"ag{i}", 806, y, 178, 66, f"Агент {i + 1}", ["agent.py, свой контейнер"], "agent")
        f.box(f"db{i}", 1090, y, 180, 66, n, [c], "store")
        f.edge(f"ag{i}", f"db{i}", [(984, y + 33), (1090, y + 33)], "свои креды", (1037, y + 20), None, "arrow")
    y = 250 + 3 * 85
    f.box("agN", 806, y, 178, 66, "Агент N", ["строка в sources.json"], "ghost")
    f.box("dbN", 1090, y, 180, 66, "Внешняя БД N", ["любое число источников"], "ghost")
    f.edge("agN", "dbN", [(984, y + 33), (1090, y + 33)], None, None, None, "arrow", dashed=True)
    A = dict(start=None, end="arrow")
    f.edge("ui_tpl", "tpl", [(216, 115), (370, 115)], "сохранить, выбрать", (293, 100), **A)
    f.edge("ui_src", "meta", [(216, 225), (370, 225)], "адрес, логин, пароль", (293, 210), **A)
    f.edge("ui_cat", "meta", [(216, 315), (370, 315)], "источник, версия", (293, 300), **A)
    f.edge("ui_diff", "meta", [(216, 405), (370, 405)], "сравнить, принять", (293, 390), **A)
    f.edge("ui_rec", "meta", [(216, 495), (370, 495)], "ключ, новые значения", (293, 480), **A)
    f.edge("ui_tpl", "ui_rec", [(36, 115), (28, 115), (28, 495), (36, 495)], None, None, **A, dashed=True)
    f.edge("tpl", "tpldb", [(630, 110), (790, 110)], "шаблоны, учёт запусков", (710, 95), **A)
    f.edge("meta", "metadb", [(500, 530), (500, 620)], "снимки, отличия, доступ", (500, 575), **A)
    f.edge("meta", "agents", [(630, 300), (790, 300)], "чтение структуры", (710, 285), **A)
    f.edge("meta", "agents", [(630, 450), (790, 450)], "поиск и UPDATE\n+ описание таблицы", (710, 428), **A, accent=True)
    f.notes.append((20, 725, "Пунктир от «Шаблоны UPDATE» к «Запись по ключу»: выбранный шаблон подставляет таблицу, ключ и новые значения в форму записи."))
    return f

def flow_diff():
    """Сравнение структуры (diff) и принятие снимка: кто кого вызывает, по шагам."""
    f = Fig("flow-diff", 1520, 760, "Схема функции сравнения структуры (diff)")
    f.box("user", 20, 200, 100, 150, "Пользователь", [], "actor")
    f.box("app", 200, 30, 950, 420, "Docker Compose: сеть проекта", [], "group")
    f.box("ui", 250, 180, 190, 190, "Интерфейс", ["раздел «Сравнение", "и история»", "ui.py, контейнер ui"])
    f.box("meta", 590, 120, 270, 270, "Сервис метаданных", ["meta.py: diff(), accept()", "structure.py: compare():", "сравнение по путям", "(вид, схема, таблица, объект)", "repository.py:", "save_snapshot(), load_snapshot()"])
    f.box("agent", 970, 180, 160, 190, "Агент источника", ["agent.py: /metadata", "structure.py:", "capture()", "REPEATABLE READ,", "READ ONLY"], "agent")
    f.box("ext", 1290, 180, 210, 190, "Внешняя БД", ["pg_namespace, pg_class,", "pg_attribute, pg_constraint,", "information_schema"], "store")
    f.box("meta_db", 500, 580, 450, 100, "БД метаданных (meta_db)", ["source, source_credential, diff_run, diff_change,", "schema_snapshot, db_schema ... constraint_column"], "store")
    A = dict(start=None, end="arrow")
    f.edge("user", "ui", [(120, 240), (250, 240)], "1. «Сравнить»\n12. «Принять\nснимок»", (185, 206), **A)
    f.edge("ui", "user", [(250, 330), (120, 330)], "11. таблица\nотличий\n16. принята\nверсия", (185, 296), **A)
    f.edge("ui", "meta", [(440, 220), (590, 220)], "2. POST /diff\n13. POST /accept", (515, 194), **A)
    f.edge("meta", "ui", [(590, 330), (440, 330)], "10. итог и\nотличия\n15. номер версии", (515, 296), **A)
    f.edge("meta", "agent", [(860, 220), (970, 220)], "4. POST\n/metadata", (915, 194), **A)
    f.edge("agent", "meta", [(970, 330), (860, 330)], "7. снимок\nструктуры", (915, 304), **A)
    f.edge("agent", "ext", [(1130, 220), (1290, 220)], "5. SELECT схем,\nтаблиц, колонок,\nключей", (1210, 186), **A)
    f.edge("ext", "agent", [(1290, 330), (1130, 330)], "6. строки\nкаталога", (1210, 304), **A)
    f.edge("meta", "meta_db", [(640, 390), (640, 580)], "3. diff_run: running\n9. новый снимок,\ndiff_change, итог\nequal или different\n14. accepted_at,\ncurrent_snapshot_id", (560, 505), **A)
    f.edge("meta_db", "meta", [(800, 580), (800, 390)], "3. адрес и пароль\nисточника\n8. принятый снимок", (890, 490), **A)
    f.notes.append((20, 725, "1-11 сравнение, 12-16 принятие. Снимок источника читается в одной транзакции REPEATABLE READ. Каждая проверка сохраняется с новым снимком и списком отличий (история)."))
    f.notes.append((20, 745, "Принятие (14) меняет только указатель текущей версии; если за это время другой пользователь принял иную версию, принятие отклоняется и нужно сравнить заново."))
    return f

def flow_update():
    """Поиск записи по полному ключу и UPDATE через агента, шаблон UPDATE."""
    f = Fig("flow-update", 1520, 800, "Схема функции поиска и обновления записи по ключу (UPDATE)")
    f.box("user", 20, 260, 100, 150, "Пользователь", [], "actor")
    f.box("app", 200, 20, 950, 480, "Docker Compose", [], "group")
    f.box("ui", 250, 210, 190, 220, "Интерфейс", ["раздел «Запись по ключу»", "ui.py: record_screen()", "поля по всем частям PK,", "«Было / Стало»,", "подтверждение"])
    f.box("tpl", 590, 50, 270, 100, "Сервис шаблонов", ["templates.py:", "create(), get(), used()"])
    f.box("meta", 590, 210, 270, 220, "Сервис метаданных", ["meta.py:", "catalog(): принятый снимок", "data(): передаёт агенту", "доступ, описание таблицы,", "ключ и новые значения"])
    f.box("meta_db", 590, 600, 270, 100, "БД метаданных (meta_db)", ["db_table, db_column,", "db_constraint, constraint_column"], "store")
    f.box("agent", 970, 210, 160, 220, "Агент источника", ["agent.py:", "record_operation()", "сверка таблицы", "со снимком,", "версия строки:", "tableoid, ctid, xmin"], "agent")
    f.box("ext", 1290, 210, 210, 220, "Внешняя БД", ["таблица источника"], "store")
    f.box("tpldb", 1290, 50, 210, 100, "БД шаблонов", ["template, template_key_value,", "template_set_value, execution"], "store")
    A = dict(start=None, end="arrow")
    f.edge("user", "ui", [(120, 280), (250, 280)], "1. источник, таблица\n7. значения ключа\n15. новые значения,\nподтверждение", (185, 238), **A)
    f.edge("ui", "user", [(250, 400), (120, 400)], "6. поля ключа\n14. запись\n22. результат", (185, 368), **A)
    f.edge("ui", "meta", [(440, 250), (590, 250)], "2. GET /catalog\n8. POST /data/record\n16. POST /data/update", (515, 222), **A)
    f.edge("meta", "ui", [(590, 400), (440, 400)], "5. описание таблицы\n13. строка, версия\n21. новая строка\nили ошибка", (515, 356), **A)
    f.edge("meta", "meta_db", [(660, 430), (660, 600)], "3. SELECT\nпринятого\nснимка", (610, 535), **A)
    f.edge("meta_db", "meta", [(790, 600), (790, 430)], "4. колонки,\nключи по\nпозициям", (845, 535), **A)
    f.edge("meta", "agent", [(860, 250), (970, 250)], "9, 17. доступ,\nописание,\nключ, значения", (915, 222), **A)
    f.edge("agent", "meta", [(970, 400), (860, 400)], "12, 20. строка\nи версия\nили ошибка", (915, 366), **A)
    f.edge("agent", "ext", [(1130, 250), (1290, 250)], "10. SELECT … WHERE\nвсе части PK\n18. UPDATE … SET …\nWHERE PK и версия", (1210, 210), **A)
    f.edge("ext", "agent", [(1290, 400), (1130, 400)], "11. строка\n19. RETURNING\nили SQLSTATE", (1210, 366), **A)
    f.edge("ui", "tpl", [(300, 210), (300, 80), (590, 80)], "23. сохранить шаблон\n24. выбрать шаблон\n25. учёт запуска", (470, 56), **A)
    f.edge("tpl", "ui", [(590, 125), (390, 125), (390, 210)], "24. ключ и\nновые значения", (470, 158), **A)
    f.edge("tpl", "tpldb", [(860, 100), (1290, 100)], "23. template, template_key_value,\ntemplate_set_value\n25. execution, used_count + 1", (1075, 62), **A)
    f.notes.append((20, 765, "1-6 форма ключа строится только по принятому снимку. 7-14 поиск по всем частям первичного ключа. 15-22 обновление: агент сверяет описание таблицы со снимком и меняет строку только при той же версии, иначе отказ 409."))
    f.notes.append((20, 785, "18 выполняется в одной транзакции: при нарушении ограничения базы изменение откатывается. 23-25 шаблон UPDATE хранит ключ и новые значения; выбранный шаблон подставляет их в форму, дальше шаги 8-22."))
    return f

# ---------- SVG
SANS = "'Liberation Sans', Arial, Helvetica, sans-serif"
BOX = {  # заливка, обводка, толщина, пунктир, скругление
    "module": ("module_fill", "module_edge", 1.4, False, 8),
    "screen": ("panel", "module_edge", 1.4, False, 8),
    "agent": ("agent_fill", "agent_edge", 1.4, False, 8),
    "ghost": ("panel", "ghost_edge", 1.3, True, 8),
}
COLW_KEY, COLW_TYPE = 60, 78

def svg(f):
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {f.w} {f.h}" role="img" aria-label={quoteattr(f.label)}>',
         f'<rect width="{f.w}" height="{f.h}" fill="{ST["ground"]}"/>']
    def text(x, y, s, size, key="ink", anchor="start", weight=400, italic=False):
        it = ' font-style="italic"' if italic else ""
        return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}"{it} text-anchor="{anchor}" '
                f'font-family="{SANS}" fill="{ST[key]}">{escape(s)}</text>')
    def rect(x, y, w, h, fill, edge, wid=1.3, dash=False, rx=0):
        d = ' stroke-dasharray="7 4"' if dash else ""
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{ST[fill]}" stroke="{ST[edge]}" stroke-width="{wid}"{d}/>'
    def shadow(x, y, w, h, rx=0):
        return f'<rect x="{x + 3}" y="{y + 3}" width="{w}" height="{h}" rx="{rx}" fill="{ST["shadow"]}" fill-opacity="0.12"/>'
    def stroke(key, w=1.3, dash=False):
        d = ' stroke-dasharray="7 4"' if dash else ""
        return f'fill="none" stroke-width="{w}"{d} stroke="{ST[key]}" stroke-linejoin="round"'
    def body_text(b, top=0):
        x, y, w, h = b["x"], b["y"] + top, b["w"], b["h"] - top
        total = 18 + 16 * len(b["lines"]); ty = y + (h - total) / 2 + 14
        r = [text(x + 14, ty, b["title"], 13.5, weight=700)]
        for i, l in enumerate(b["lines"]):
            r.append(text(x + 14, ty + 19 + 16 * i, l, 11.5, "muted"))
        return r
    for b in f.boxes:
        x, y, w, h, k = b["x"], b["y"], b["w"], b["h"], b["kind"]
        if k == "actor":
            cx = x + w / 2; st = stroke("line", 1.8)
            o.append(f'<circle cx="{cx}" cy="{y + 18}" r="14" fill="{ST["module_fill"]}" stroke="{ST["line"]}" stroke-width="1.8"/>')
            for p1, p2 in (((cx, y + 32), (cx, y + 82)), ((cx - 26, y + 50), (cx + 26, y + 50)),
                           ((cx, y + 82), (cx - 22, y + 118)), ((cx, y + 82), (cx + 22, y + 118))):
                o.append(f'<line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" {st} stroke-linecap="round"/>')
            o.append(text(cx, y + 140, b["title"], 13.5, anchor="middle", weight=700))
            continue
        if k == "group":
            o.append(rect(x, y, w, h, "group_fill", "group_edge", 1.3, True, 10))
            o.append(text(x + 16, y + 26, b["title"], 14, "group_ink", weight=700))
            if b["lines"]: o.append(text(x + 16, y + 44, b["lines"][0], 11.5, "muted"))
            continue
        if k == "store":
            ry = min(12, h * 0.12)
            o.append(f'<path d="M{x + 3},{y + ry + 3} v{h - 2 * ry} a{w / 2},{ry} 0 0 0 {w},0 v{-(h - 2 * ry)} z" fill="{ST["shadow"]}" fill-opacity="0.12"/>')
            o.append(f'<path d="M{x},{y + ry} v{h - 2 * ry} a{w / 2},{ry} 0 0 0 {w},0 v{-(h - 2 * ry)} a{w / 2},{ry} 0 0 0 {-w},0 z" '
                     f'fill="{ST["store_fill"]}" stroke="{ST["store_edge"]}" stroke-width="1.5"/>')
            o.append(f'<path d="M{x},{y + ry} a{w / 2},{ry} 0 0 0 {w},0" fill="none" stroke="{ST["store_edge"]}" stroke-width="1.5"/>')
            o += body_text(b, int(ry))
            continue
        fill, edge, wid, dash, rx = BOX.get(k, BOX["module"])
        if not dash: o.append(shadow(x, y, w, h, rx))
        o.append(rect(x, y, w, h, fill, edge, wid, dash, rx))
        o += body_text(b)
    for t in f.tables:
        x, y, w, h = t["x"], t["y"], t["w"], t["h"]
        a = t["accent"]
        head, edge, alt = ("acc_head", "acc_edge", "acc_row") if a else ("tbl_head", "tbl_edge", "tbl_row")
        o.append(shadow(x, y, w, h))
        o.append(rect(x, y, w, h, "panel", edge))
        for i in range(len(t["rows"])):
            if i % 2: o.append(f'<rect x="{x}" y="{y + HEAD + ROW * i}" width="{w}" height="{ROW}" fill="{ST[alt]}"/>')
            if i: o.append(f'<line x1="{x}" y1="{y + HEAD + ROW * i}" x2="{x + w}" y2="{y + HEAD + ROW * i}" stroke="{ST["grid"]}" stroke-width="0.8"/>')
        for cx in (x + COLW_KEY, x + w - COLW_TYPE):
            o.append(f'<line x1="{cx}" y1="{y + HEAD}" x2="{cx}" y2="{y + h}" stroke="{ST["grid"]}" stroke-width="0.8"/>')
        o.append(rect(x, y, w, HEAD, head, edge))
        o.append(rect(x, y, w, h, "none", edge))
        o.append(text(x + w / 2, y + 19, t["title"], 13, weight=700, anchor="middle"))
        for i, r in enumerate(t["rows"]):
            ry = y + HEAD + ROW * i + 14
            if r["mark"]:
                o.append(text(x + COLW_KEY / 2, ry, r["mark"].strip().replace(" ", "/"), 9 if len(r["mark"].strip()) > 5 else 9.5, "key", "middle", weight=700))
            o.append(text(x + COLW_KEY + 8, ry, r["name"], 11.5, "nullable" if r["null"] else "ink"))
            o.append(text(x + w - COLW_TYPE + 8, ry, r["type"], 10.5, "muted"))
    def ends(p, q, kind, key):
        """q лежит на границе сущности, p на линии перед ней."""
        dx = (q[0] > p[0]) - (q[0] < p[0]); dy = (q[1] > p[1]) - (q[1] < p[1])
        nx, ny = -dy, dx; x, y = q; s = []
        def seg(a, b): s.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" {stroke(key)}/>')
        def tick(d): seg((x - dx * d + nx * 7, y - dy * d + ny * 7), (x - dx * d - nx * 7, y - dy * d - ny * 7))
        if kind == "many":
            b = (x - dx * 13, y - dy * 13)
            seg(b, (x + nx * 7, y + ny * 7)); seg(b, (x - nx * 7, y - ny * 7))
        elif kind == "one":
            tick(6); tick(11)
        elif kind == "opt":
            tick(6)
            s.append(f'<circle cx="{x - dx * 15}" cy="{y - dy * 15}" r="4.5" stroke-width="1.3" fill="{ST["panel"]}" stroke="{ST[key]}"/>')
        elif kind == "arrow":
            pts = f"{x},{y} {x - dx * 11 + nx * 5},{y - dy * 11 + ny * 5} {x - dx * 11 - nx * 5},{y - dy * 11 - ny * 5}"
            s.append(f'<polygon points="{pts}" fill="{ST[key]}"/>')
        return s
    er = f.name.startswith("er-")
    for e in f.edges:
        key = "accent" if e["accent"] else "line"
        pts = " ".join(f"{x},{y}" for x, y in e["pts"])
        o.append(f'<polyline points="{pts}" {stroke(key, 2.2 if e["accent"] else 1.3, e["dashed"])}/>')
        o += ends(e["pts"][-2], e["pts"][-1], e["end"], key)
        if e["start"]: o += ends(e["pts"][1], e["pts"][0], e["start"], key)
    groups = [g for g in f.boxes if g["kind"] == "group"]
    for e in f.edges:
        if not e["label"]: continue
        lines = e["label"].split("\n"); x, y = e["at"]
        wide = max(len(l) for l in lines) * 6.2 + 10; hh = 14 * len(lines) + 2
        inside = any(g["x"] < x < g["x"] + g["w"] and g["y"] < y < g["y"] + g["h"] for g in groups)
        o.append(f'<rect x="{x - wide / 2}" y="{y - hh / 2}" width="{wide}" height="{hh}" fill="{ST["group_fill" if inside else "ground"]}"/>')
        for i, l in enumerate(lines):
            o.append(text(x, y - hh / 2 + 12 + 14 * i, l, 11.5, "accent" if e["accent"] else "ink", "middle",
                          700 if e["accent"] else 400, italic=er))
    for g in groups:  # рамка группы поверх подложек подписей
        o.append(rect(g["x"], g["y"], g["w"], g["h"], "none", "group_edge", 1.3, True, 10))
    for x, y, s in f.notes:
        o.append(text(x, y, s, 11, "muted", italic=True))
    o.append("</svg>")
    return "\n".join(o)

# ---------- draw.io
def drawio(f):
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    geo = {}
    A = quoteattr
    FONT = "fontFamily=Liberation Sans;"
    for t in f.tables:
        head, edge = (ST["acc_head"], ST["acc_edge"]) if t["accent"] else (ST["tbl_head"], ST["tbl_edge"])
        cells.append(f'<mxCell id={A(t["id"])} value={A(t["title"])} style="swimlane;fontStyle=1;startSize={HEAD};fillColor={head};strokeColor={edge};swimlaneFillColor=#FFFFFF;{FONT}shadow=1;collapsible=0;" vertex="1" parent="1"><mxGeometry x="{t["x"]}" y="{t["y"]}" width="{t["w"]}" height="{t["h"]}" as="geometry"/></mxCell>')
        geo[t["id"]] = t
        for i, r in enumerate(t["rows"]):
            mark = r["mark"].strip().replace(" ", "/")
            val = f'{mark + " " if mark else ""}{r["name"]} : {r["type"]}'
            colr = ST["nullable"] if r["null"] else ST["ink"]
            cells.append(f'<mxCell id={A(t["id"] + "_" + r["name"])} value={A(val)} style="text;{FONT}fontSize=11;align=left;spacingLeft=8;fontColor={colr};" vertex="1" parent={A(t["id"])}><mxGeometry y="{HEAD + ROW * i}" width="{t["w"]}" height="{ROW}" as="geometry"/></mxCell>')
    for b in f.boxes:
        geo[b["id"]] = b
        val = f'<b>{escape(b["title"])}</b>' + "".join(f"<br>{escape(l)}" for l in b["lines"])
        k = b["kind"]
        if k == "actor":
            cells.append(f'<mxCell id={A(b["id"])} value={A(b["title"])} style="shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;fontStyle=1;{FONT}fillColor={ST["module_fill"]};" vertex="1" parent="1"><mxGeometry x="{b["x"] + b["w"] / 2 - 15}" y="{b["y"]}" width="30" height="118" as="geometry"/></mxCell>')
            continue
        if k == "store":
            st = f'shape=cylinder3;size=12;boundedLbl=1;fillColor={ST["store_fill"]};strokeColor={ST["store_edge"]};shadow=1;'
        elif k == "group":
            st = f'rounded=1;arcSize=3;dashed=1;fillColor={ST["group_fill"]};strokeColor={ST["group_edge"]};verticalAlign=top;'
        else:
            fill, edge, _, dash, _ = BOX.get(k, BOX["module"])
            st = f'rounded=1;arcSize=6;fillColor={ST[fill]};strokeColor={ST[edge]};' + ("dashed=1;" if dash else "shadow=1;")
        cells.append(f'<mxCell id={A(b["id"])} value={A(val)} style="{st}html=1;whiteSpace=wrap;align=left;spacingLeft=10;{FONT}" vertex="1" parent="1"><mxGeometry x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" as="geometry"/></mxCell>')
    arrow = {"many": "ERmany", "one": "ERmandOne", "opt": "ERzeroToOne", "arrow": "block", None: "none"}
    for i, e in enumerate(f.edges):
        a, b = geo[e["a"]], geo[e["b"]]
        (sx, sy), (tx, ty) = e["pts"][0], e["pts"][-1]
        st = (f'edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;{FONT}startArrow={arrow[e["start"]]};endArrow={arrow[e["end"]]};'
              f'exitX={(sx - a["x"]) / a["w"]:.4f};exitY={(sy - a["y"]) / a["h"]:.4f};exitPerimeter=0;'
              f'entryX={(tx - b["x"]) / b["w"]:.4f};entryY={(ty - b["y"]) / b["h"]:.4f};entryPerimeter=0;'
              + ("dashed=1;" if e["dashed"] else "")
              + (f'strokeColor={ST["accent"]};strokeWidth=2;fontColor={ST["accent"]};fontStyle=1;' if e["accent"] else f'strokeColor={ST["line"]};'))
        pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in e["pts"][1:-1])
        val = (e["label"] or "").replace("\n", "<br>")
        cells.append(f'<mxCell id="e{i}" value={A(val)} style={A(st)} edge="1" parent="1" source={A(e["a"])} target={A(e["b"])}><mxGeometry relative="1" as="geometry">' +
                     (f'<Array as="points">{pts}</Array>' if pts else "") + '</mxGeometry></mxCell>')
    for i, (x, y, s) in enumerate(f.notes):
        cells.append(f'<mxCell id="n{i}" value={A(s)} style="text;align=left;{FONT}fontSize=10;fontStyle=2;fontColor={ST["muted"]};" vertex="1" parent="1"><mxGeometry x="{x}" y="{y - 14}" width="{f.w - 40}" height="20" as="geometry"/></mxCell>')
    return (f'<mxfile host="app.diagrams.net"><diagram name={A(f.label)}><mxGraphModel dx="{f.w}" dy="{f.h}" grid="1" gridSize="10" page="1" pageWidth="{f.w}" pageHeight="{f.h}"><root>'
            + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>\n")

FIGS = (er_meta, er_tpl, functional, flow_diff, flow_update)
if __name__ == "__main__":
    import cairosvg, xml.dom.minidom as md
    for build in FIGS:
        f = build()
        s = svg(f)
        (OUT / f"{f.name}.svg").write_text(s, encoding="utf-8")
        cairosvg.svg2png(bytestring=s.encode(), write_to=str(OUT / f"{f.name}.png"), output_width=f.w * 2)
        d = drawio(f); md.parseString(d)
        (OUT / f"{f.name}.drawio").write_text(d, encoding="utf-8")
        print(f.name, "ok")
