"""Строит ER-диаграммы, функциональную схему и схемы двух функций (diff и INSERT) в SVG, PNG и .drawio.

Таблицы и колонки берутся из docs/diagrams/schema.json (снимок каталога PostgreSQL
после применения db/*/01_schema.sql), координаты и связи заданы здесь.
Запуск: python tools/diagrams.py
"""
import json, sys
from html import escape
from pathlib import Path
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "diagrams"
SCHEMA = json.loads((OUT / "schema.json").read_text(encoding="utf-8"))
HEAD, ROW = 28, 20
LIGHT = dict(ink="#16242E", muted="#62727D", line="#7C8D98", panel="#FFFFFF", band="#E4EBEF",
             accent="#0B6E8A", accentband="#CFE7EE", ground="#FFFFFF")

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

# ---------- описание диаграмм
def er_meta():
    f = Fig("er-meta", 1250, 560, "ER-диаграмма хранилища метаданных")
    X = (20, 340, 660, 980)
    so = f.table("meta", "source", X[0], 20)
    sc = f.table("meta", "db_schema", X[1], 20)
    tb = f.table("meta", "db_table", X[2], 20)
    co = f.table("meta", "db_column", X[3], 20)
    cn = f.table("meta", "db_constraint", X[2], 230)
    cc = f.table("meta", "constraint_column", X[3], 400, accent=True)
    sr = f.table("meta", "sync_run", X[0], 290)
    di = f.table("meta", "diff_item", X[1], 290)
    def h(a, ai, b, bi, label, start="one", end="many"):
        x1, x2 = a["x"] + a["w"], b["x"]; m = (x1 + x2) // 2
        y1, y2 = rowy(a, ai), rowy(b, bi)
        at = (m, (y1 + y2) // 2) if "\n" in label else (m, y1 - 15)
        f.edge(a["id"], b["id"], [(x1, y1), (m, y1), (m, y2), (x2, y2)], label, at, start, end)
    def v(a, b, x, label, start="one"):
        y1, y2 = a["y"] + a["h"], b["y"]
        f.edge(a["id"], b["id"], [(x, y1), (x, y2)], label, (x, (y1 + y2) // 2), start, "many")
    h(so, 0, sc, 1, "схемы"); h(sc, 0, tb, 1, "таблицы"); h(tb, 0, co, 1, "колонки")
    v(tb, cn, 730, "ограничения\nтаблицы"); v(tb, cn, 850, "цель FK", "opt")
    h(cn, 0, cc, 0, "состав\nключа")
    v(co, cc, 1050, "колонка\nключа"); v(co, cc, 1170, "колонка\nродителя", "opt")
    v(so, sr, 150, "запуски"); h(sr, 0, di, 1, "отличия")
    f.notes.append((20, 535, "PK первичный ключ  ·  FK внешний ключ  ·  UQ входит в UNIQUE  ·  серым: допускает NULL  ·  две черты: ровно один  ·  кольцо с чертой: ноль или один  ·  вилка: много"))
    return f

def er_tpl():
    f = Fig("er-templates", 1000, 470, "ER-диаграмма БД шаблонов")
    t = f.table("tpl", "template", 380, 20, 260)
    p = f.table("tpl", "template_param", 720, 20, 260)
    r = f.table("tpl", "template_run", 720, 220, 260)
    g = f.box("meta", 20, 58, 230, 100, "Хранилище метаданных", ["другая БД:", "meta.source, meta.db_table"], "ghost")
    f.edge("template", "template_param", [(640, rowy(t, 0)), (720, rowy(p, 0))], "параметры", (680, rowy(t, 0) - 15), "one", "many")
    y = t["y"] + t["h"] - 30
    f.edge("template", "template_run", [(640, y), (680, y), (680, rowy(r, 1)), (720, rowy(r, 1))], "запуски", (680, 250), "opt", "many")
    y = rowy(t, 3)
    f.edge("template", "meta", [(380, y), (250, y)], "сверка по именам,\nбез FK", (315, y - 22), None, "arrow", dashed=True)
    f.notes.append((20, 445, "PK первичный ключ  ·  UQ входит в UNIQUE  ·  серым: допускает NULL  ·  две черты: ровно один  ·  кольцо с чертой: ноль или один  ·  вилка: много"))
    return f

def functional():
    f = Fig("functional", 1270, 700, "Функциональная схема")
    ix, iw = 36, 180
    f.box("ui", 20, 30, 212, 520, "Интерфейс", [], "group")
    f.box("ui_tpl", ix, 80, iw, 70, "Шаблоны INSERT", ["сохранить, запустить"], "screen")
    f.box("ui_view", ix, 210, iw, 70, "Просмотр таблиц", ["схема и строки"], "screen")
    f.box("ui_ins", ix, 300, iw, 70, "Форма INSERT", ["поля строятся по схеме"], "screen")
    f.box("ui_chk", ix, 450, iw, 70, "Сверка и diff", ["отчёт, применить"], "screen")
    mx, mw = 370, 250
    f.box("tpl", mx, 70, mw, 90, "Сервис шаблонов", ["хранит INSERT и параметры,", "ведёт историю запусков"])
    f.box("exec", mx, 220, mw, 130, "Исполнитель запросов", ["берёт схему из хранилища,", "проверяет значения,", "собирает SELECT и INSERT", "с параметрами"])
    f.box("cat", mx, 420, mw, 130, "Каталог метаданных", ["загрузка: внешняя БД → хранилище", "сверка: одинаково или нет", "diff: что именно отличается,", "применение отличий"])
    f.box("tpldb", 770, 70, 210, 90, "БД шаблонов", ["схема tpl, свой логин"], "store")
    f.box("metadb", mx, 610, mw, 70, "Хранилище метаданных", ["схема meta, свой логин"], "store")
    f.box("agents", 770, 200, 210, 380, "Агенты источников", ["по одному на БД из sources.json"], "group")
    names = (("LEGO", "1,9 млн записей"), ("Формула-1", "903 тыс. записей"), ("TPC-H", "433 тыс. записей"))
    for i, (n, c) in enumerate(names):
        y = 250 + i * 80
        f.box(f"ag{i}", 786, y, 178, 66, f"Агент {i + 1}", ["свои креды: _ro и _rw"], "agent")
        f.box(f"db{i}", 1070, y, 180, 66, n, [c], "store")
        f.edge(f"ag{i}", f"db{i}", [(964, y + 33), (1070, y + 33)], "своя роль", (1017, y + 20), None, "arrow")
    y = 250 + 3 * 80
    f.box("agN", 786, y, 178, 66, "Агент N", ["новая строка в sources.json"], "ghost")
    f.box("dbN", 1070, y, 180, 66, "Внешняя БД N", ["любое число источников"], "ghost")
    f.edge("agN", "dbN", [(964, y + 33), (1070, y + 33)], None, None, None, "arrow", dashed=True)
    f.edge("ui_tpl", "tpl", [(216, 115), (370, 115)], "сохранить, запустить", (301, 100), None, "arrow")
    f.edge("ui_view", "exec", [(216, 245), (370, 245)], "таблица, фильтр", (301, 230), None, "arrow")
    f.edge("ui_ins", "exec", [(216, 335), (370, 335)], "значения формы", (301, 320), None, "arrow")
    f.edge("ui_chk", "cat", [(216, 485), (370, 485)], "сверить, применить", (301, 470), None, "arrow")
    f.edge("tpl", "exec", [(495, 160), (495, 220)], "выполнить шаблон", (495, 190), None, "arrow")
    f.edge("exec", "cat", [(495, 350), (495, 420)], "схема только отсюда", (495, 385), None, "arrow", accent=True)
    f.edge("cat", "metadb", [(495, 550), (495, 610)], "снимок, отличия", (495, 580), None, "arrow")
    f.edge("tpl", "tpldb", [(620, 115), (770, 115)], "шаблоны, запуски", (695, 100), None, "arrow")
    f.edge("exec", "agents", [(620, 285), (770, 285)], "запрос + параметры", (695, 270), None, "arrow")
    f.edge("cat", "agents", [(620, 485), (770, 485)], "чтение\ninformation_schema", (695, 462), None, "arrow")
    return f

def flow_diff():
    """Сверка и применение отличий: кто кого вызывает, по шагам."""
    f = Fig("flow-diff", 1500, 720, "Схема функции сверки (diff)")
    f.box("user", 20, 200, 100, 150, "Пользователь", [], "actor")
    f.box("app", 200, 30, 950, 420, "Приложение (контейнер mh-app)", [], "group")
    f.box("ui", 250, 180, 190, 190, "Интерфейс", ["экран «Сверка и diff»", "web.py, sync.html"])
    f.box("cat", 590, 120, 270, 270, "Каталог метаданных", ["catalog.py", "check(): сверка", "diff_snapshots():", "сравнение по путям", "схема.таблица.объект", "apply(): применение"])
    f.box("agent", 970, 180, 160, 190, "Агент источника", ["agent.py", "snapshot()", "роль <код>_ro"], "agent")
    f.box("ext", 1270, 180, 210, 190, "Внешняя БД", ["information_schema", "pg_constraint"], "store")
    f.box("meta", 520, 560, 420, 90, "Хранилище метаданных", ["meta.db_schema … constraint_column,", "meta.sync_run, meta.diff_item"], "store")
    A = dict(start=None, end="arrow")
    f.edge("user", "ui", [(120, 240), (250, 240)], "1. «Сверить»\n12. «Применить»", (185, 214), **A)
    f.edge("ui", "user", [(250, 320), (120, 320)], "11. таблица\nотличий\n21. итог", (185, 290), **A)
    f.edge("ui", "cat", [(440, 220), (590, 220)], "2. check(код)\n13. apply(запуск)", (515, 194), **A)
    f.edge("cat", "ui", [(590, 330), (440, 330)], "10. отличия\n20. итог", (515, 304), **A)
    f.edge("cat", "agent", [(860, 220), (970, 220)], "4, 14.\nsnapshot()", (915, 194), **A)
    f.edge("agent", "cat", [(970, 330), (860, 330)], "7, 17. живой\nснимок", (915, 304), **A)
    f.edge("agent", "ext", [(1130, 220), (1270, 220)], "5, 15. SELECT\ninformation_schema,\npg_constraint", (1200, 186), **A)
    f.edge("ext", "agent", [(1270, 330), (1130, 330)], "6, 16. таблицы,\nколонки, ключи", (1200, 304), **A)
    f.edge("cat", "meta", [(640, 390), (640, 560)], "3. sync_run: RUNNING\n9. diff_item,\nитог SAME или DIFF\n19. изменения db_*,\nитог APPLIED", (562, 488), **A)
    f.edge("meta", "cat", [(800, 560), (800, 390)], "8, 18. сохранённый\nснимок источника", (884, 488), **A)
    f.notes.append((20, 690, "1-11 сверка, 12-21 применение. Шаги 14-18 повторяют снимок: если отличия уже другие, применение отменяется. Шаг 19 выполняется одной транзакцией: удаления, изменения, добавления."))
    return f

def flow_insert():
    """Форма INSERT по хранилищу, вставка через агента и шаблон INSERT."""
    f = Fig("flow-insert", 1500, 900, "Схема функции формирования и выполнения INSERT")
    f.box("user", 20, 260, 100, 150, "Пользователь", [], "actor")
    f.box("app", 200, 20, 950, 640, "Приложение (контейнер mh-app)", [], "group")
    f.box("ui", 250, 230, 190, 180, "Интерфейс", ["экран «Форма INSERT»", "web.py, insert.html"])
    f.box("tpl", 590, 50, 270, 100, "Сервис шаблонов", ["templates_service.py", "save(), run()"])
    f.box("exec", 590, 210, 270, 200, "Исполнитель запросов", ["executor.py", "form(): поля формы", "11. coerce(): проверка", "значений по типам", "build_insert(): INSERT", "_explain(): текст ошибки"])
    f.box("cat", 590, 520, 270, 100, "Каталог метаданных", ["catalog.py, describe():", "описание таблицы, кэш"])
    f.box("meta", 590, 760, 270, 90, "Хранилище метаданных", ["db_column, db_constraint,", "constraint_column"], "store")
    f.box("agent", 970, 230, 160, 180, "Агент источника", ["agent.py, run()", "роль <код>_rw"], "agent")
    f.box("ext", 1270, 230, 210, 180, "Внешняя БД", ["таблица источника"], "store")
    f.box("tpldb", 1270, 50, 210, 100, "БД шаблонов", ["tpl.template,", "template_param, template_run"], "store")
    A = dict(start=None, end="arrow")
    f.edge("user", "ui", [(120, 290), (250, 290)], "1. выбор таблицы\n9. значения,\n«Вставить»", (185, 256), **A)
    f.edge("ui", "user", [(250, 390), (120, 390)], "8. форма\n17. результат", (185, 364), **A)
    f.edge("ui", "exec", [(440, 270), (590, 270)], "2. form(таблица)\n10. значения\nи режимы полей", (515, 236), **A)
    f.edge("exec", "ui", [(590, 380), (440, 380)], "7. поля формы\n16. строка или\nтекст ошибки", (515, 346), **A)
    f.edge("exec", "cat", [(650, 410), (650, 520)], "3. describe()", (590, 465), **A)
    f.edge("cat", "exec", [(800, 520), (800, 410)], "6. колонки,\nключи, CHECK", (880, 465), **A)
    f.edge("cat", "meta", [(650, 620), (650, 760)], "4. SELECT из\ndb_column,\ndb_constraint,\nconstraint_column", (580, 690), **A)
    f.edge("meta", "cat", [(800, 760), (800, 620)], "5. колонки, типы,\nключи по позициям", (885, 690), **A)
    f.edge("exec", "agent", [(860, 270), (970, 270)], "12. INSERT …\nRETURNING *\n+ параметры", (915, 236), **A)
    f.edge("agent", "exec", [(970, 380), (860, 380)], "15. строка\nили ошибка", (915, 354), **A)
    f.edge("agent", "ext", [(1130, 270), (1270, 270)], "13. COMMIT или\nROLLBACK", (1200, 244), **A)
    f.edge("ext", "agent", [(1270, 380), (1130, 380)], "14. RETURNING *\nили SQLSTATE\nи ограничение", (1200, 346), **A)
    f.edge("ui", "tpl", [(345, 230), (345, 100), (590, 100)], "18. сохранить\n19. запустить", (465, 72), **A)
    f.edge("tpl", "exec", [(725, 150), (725, 210)], "19. run_template()", (800, 180), **A)
    f.edge("tpl", "tpldb", [(860, 100), (1270, 100)], "18. tpl.template, template_param\n20. template_run: OK или FAILED", (1065, 72), **A)
    f.notes.append((20, 880, "1-8 форма строится только по хранилищу. 9-17 вставка: при ошибке типа (11) запрос в БД не уходит; «Проверить без сохранения» выполняет тот же INSERT с ROLLBACK. 18-20 шаблон: запуск проходит шаги 3-6 и 12-15."))
    return f

# ---------- SVG
def c(mode, key):
    return LIGHT[key] if mode == "file" else f"var(--d-{key})"

def paint(mode, attr, key):
    return f'{attr}="{LIGHT[key]}"' if mode == "file" else f'style="{attr}:var(--d-{key})"'

def svg(f, mode):
    SANS = "'DejaVu Sans', Arial, sans-serif" if mode == "file" else "var(--sans)"
    MONO = "'DejaVu Sans Mono', monospace" if mode == "file" else "var(--mono)"
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {f.w} {f.h}" role="img" aria-label={quoteattr(f.label)}>']
    if mode == "file":
        o.append(f'<rect width="{f.w}" height="{f.h}" fill="{LIGHT["ground"]}"/>')
    P = lambda a, k: paint(mode, a, k)
    def text(x, y, s, size, key="ink", anchor="start", weight=400, font=SANS):
        look = (f'font-family="{font}" fill="{LIGHT[key]}"' if mode == "file"
                else f'style="font-family:{font};fill:var(--d-{key})"')
        return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" {look}>{escape(s)}</text>'
    def stroke(key, w=1.2, dash=False):
        d = ' stroke-dasharray="6 4"' if dash else ""
        return f'fill="none" stroke-width="{w}"{d} ' + P("stroke", key)
    for b in f.boxes:
        x, y, w, h, k = b["x"], b["y"], b["w"], b["h"], b["kind"]
        if k == "actor":
            cx = x + w / 2; st = stroke("ink", 1.6)
            o.append(f'<circle cx="{cx}" cy="{y + 18}" r="14" {st}/>')
            for p1, p2 in (((cx, y + 32), (cx, y + 82)), ((cx - 26, y + 50), (cx + 26, y + 50)),
                         ((cx, y + 82), (cx - 22, y + 118)), ((cx, y + 82), (cx + 22, y + 118))):
                o.append(f'<line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" {st}/>')
            o.append(text(cx, y + 140, b["title"], 13, anchor="middle", weight=700))
            continue
        if k == "group":
            o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" stroke-width="1.2" stroke-dasharray="6 4" fill="none" {P("stroke", "line")}/>')
            o.append(text(x + 16, y + 26, b["title"], 13.5, weight=700))
            if b["lines"]: o.append(text(x + 16, y + 44, b["lines"][0], 11, "muted"))
            continue
        fillk = {"store": "band", "ghost": "panel"}.get(k, "panel")
        dash = ' stroke-dasharray="6 4"' if k == "ghost" else ""
        wid = 1.8 if k == "store" else 1.2
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" stroke-width="{wid}"{dash} '
                 f'style="fill:{c(mode, fillk)};stroke:{c(mode, "line")}"/>' if mode != "file" else
                 f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" stroke-width="{wid}"{dash} fill="{LIGHT[fillk]}" stroke="{LIGHT["line"]}"/>')
        total = 18 + 16 * len(b["lines"]); ty = y + (h - total) / 2 + 14
        o.append(text(x + 14, ty, b["title"], 13, weight=700))
        for i, l in enumerate(b["lines"]):
            o.append(text(x + 14, ty + 19 + 16 * i, l, 11, "muted"))
    for t in f.tables:
        x, y, w, h = t["x"], t["y"], t["w"], t["h"]
        band = "accentband" if t["accent"] else "band"
        edge = "accent" if t["accent"] else "line"
        if mode == "file":
            o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" fill="{LIGHT["panel"]}" stroke="{LIGHT[edge]}" stroke-width="1.3"/>')
            o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{HEAD}" rx="3" fill="{LIGHT[band]}" stroke="{LIGHT[edge]}" stroke-width="1.3"/>')
        else:
            o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" stroke-width="1.3" style="fill:var(--d-panel);stroke:var(--d-{edge})"/>')
            o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{HEAD}" rx="3" stroke-width="1.3" style="fill:var(--d-{band});stroke:var(--d-{edge})"/>')
        o.append(text(x + 10, y + 19, t["title"], 12.5, weight=700, font=MONO))
        for i, r in enumerate(t["rows"]):
            ry = y + HEAD + ROW * i + 14
            key = "muted" if r["null"] else "ink"
            if r["mark"]:
                o.append(text(x + 8, ry, r["mark"].strip().replace(" ", "/"), 9, "accent", weight=700, font=MONO))
            o.append(text(x + 46, ry, r["name"], 11, key, font=MONO))
            o.append(text(x + w - 8, ry, r["type"], 9.5, "muted", "end", font=MONO))
    def ends(p, q, kind, key):
        """q лежит на границе сущности, p на линии перед ней."""
        dx = (q[0] > p[0]) - (q[0] < p[0]); dy = (q[1] > p[1]) - (q[1] < p[1])
        nx, ny = -dy, dx; x, y = q; s = []
        def seg(a, b): s.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" {stroke(key)}/>')
        def tick(d): seg((x - dx * d + nx * 6, y - dy * d + ny * 6), (x - dx * d - nx * 6, y - dy * d - ny * 6))
        if kind == "many":
            b = (x - dx * 12, y - dy * 12)
            seg(b, (x + nx * 6, y + ny * 6)); seg(b, (x - nx * 6, y - ny * 6))
        elif kind == "one":
            tick(6); tick(11)
        elif kind == "opt":
            tick(6)
            s.append(f'<circle cx="{x - dx * 14}" cy="{y - dy * 14}" r="4" stroke-width="1.2" ' +
                     (f'fill="{LIGHT["panel"]}" stroke="{LIGHT[key]}"/>' if mode == "file" else f'style="fill:var(--d-panel);stroke:var(--d-{key})"/>'))
        elif kind == "arrow":
            pts = f"{x},{y} {x - dx * 9 + nx * 4.5},{y - dy * 9 + ny * 4.5} {x - dx * 9 - nx * 4.5},{y - dy * 9 - ny * 4.5}"
            s.append(f'<polygon points="{pts}" {P("fill", key)}/>')
        return s
    for e in f.edges:
        key = "accent" if e["accent"] else "line" if f.name.startswith("er-") else "ink"
        pts = " ".join(f"{x},{y}" for x, y in e["pts"])
        o.append(f'<polyline points="{pts}" {stroke(key, 1.8 if e["accent"] else 1.2, e["dashed"])}/>')
        o += ends(e["pts"][-2], e["pts"][-1], e["end"], key)
        if e["start"]: o += ends(e["pts"][1], e["pts"][0], e["start"], key)
    for e in f.edges:
        if not e["label"]: continue
        lines = e["label"].split("\n"); x, y = e["at"]
        wide = max(len(l) for l in lines) * 6.4 + 8; hh = 14 * len(lines) + 2
        ground = "ground"
        o.append(f'<rect x="{x - wide / 2}" y="{y - hh / 2}" width="{wide}" height="{hh}" ' +
                 (f'fill="{LIGHT[ground]}"/>' if mode == "file" else 'style="fill:var(--d-ground)"/>'))
        for i, l in enumerate(lines):
            o.append(text(x, y - hh / 2 + 12 + 14 * i, l, 11, "accent" if e["accent"] else "ink", "middle", 700 if e["accent"] else 400))
    for x, y, s in f.notes:
        o.append(text(x, y, s, 10.5, "muted"))
    o.append("</svg>")
    return "\n".join(o)

# ---------- draw.io
def drawio(f):
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    geo = {}
    A = quoteattr
    for t in f.tables:
        fill = LIGHT["accentband"] if t["accent"] else LIGHT["band"]
        cells.append(f'<mxCell id={A(t["id"])} value={A(t["title"])} style="swimlane;fontStyle=1;startSize={HEAD};fillColor={fill};swimlaneFillColor=#FFFFFF;fontFamily=Courier New;align=left;spacingLeft=8;collapsible=0;" vertex="1" parent="1"><mxGeometry x="{t["x"]}" y="{t["y"]}" width="{t["w"]}" height="{t["h"]}" as="geometry"/></mxCell>')
        geo[t["id"]] = t
        for i, r in enumerate(t["rows"]):
            mark = r["mark"].strip().replace(" ", "/")
            val = f'{mark + " " if mark else ""}{r["name"]} : {r["type"]}'
            colr = LIGHT["muted"] if r["null"] else LIGHT["ink"]
            cells.append(f'<mxCell id={A(t["id"] + "_" + r["name"])} value={A(val)} style="text;fontFamily=Courier New;fontSize=11;align=left;spacingLeft=8;fontColor={colr};" vertex="1" parent={A(t["id"])}><mxGeometry y="{HEAD + ROW * i}" width="{t["w"]}" height="{ROW}" as="geometry"/></mxCell>')
    for b in f.boxes:
        geo[b["id"]] = b
        val = f'<b>{escape(b["title"])}</b>' + "".join(f"<br>{escape(l)}" for l in b["lines"])
        k = b["kind"]
        if k == "actor":
            cells.append(f'<mxCell id={A(b["id"])} value={A(b["title"])} style="shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;fontStyle=1;" vertex="1" parent="1"><mxGeometry x="{b["x"] + b["w"] / 2 - 15}" y="{b["y"]}" width="30" height="118" as="geometry"/></mxCell>')
            continue
        st = {"group": "dashed=1;fillColor=none;verticalAlign=top;", "ghost": "dashed=1;fillColor=#FFFFFF;",
              "store": f'fillColor={LIGHT["band"]};strokeWidth=2;'}.get(k, "fillColor=#FFFFFF;")
        cells.append(f'<mxCell id={A(b["id"])} value={A(val)} style="rounded=1;arcSize=4;html=1;whiteSpace=wrap;align=left;spacingLeft=10;{st}" vertex="1" parent="1"><mxGeometry x="{b["x"]}" y="{b["y"]}" width="{b["w"]}" height="{b["h"]}" as="geometry"/></mxCell>')
    arrow = {"many": "ERmany", "one": "ERmandOne", "opt": "ERzeroToOne", "arrow": "block", None: "none"}
    for i, e in enumerate(f.edges):
        a, b = geo[e["a"]], geo[e["b"]]
        (sx, sy), (tx, ty) = e["pts"][0], e["pts"][-1]
        st = (f'edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;startArrow={arrow[e["start"]]};endArrow={arrow[e["end"]]};'
              f'exitX={(sx - a["x"]) / a["w"]:.4f};exitY={(sy - a["y"]) / a["h"]:.4f};exitPerimeter=0;'
              f'entryX={(tx - b["x"]) / b["w"]:.4f};entryY={(ty - b["y"]) / b["h"]:.4f};entryPerimeter=0;'
              + ("dashed=1;" if e["dashed"] else "") + (f'strokeColor={LIGHT["accent"]};strokeWidth=2;' if e["accent"] else ""))
        pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in e["pts"][1:-1])
        val = (e["label"] or "").replace("\n", "<br>")
        cells.append(f'<mxCell id="e{i}" value={A(val)} style={A(st)} edge="1" parent="1" source={A(e["a"])} target={A(e["b"])}><mxGeometry relative="1" as="geometry">' +
                     (f'<Array as="points">{pts}</Array>' if pts else "") + '</mxGeometry></mxCell>')
    for i, (x, y, s) in enumerate(f.notes):
        cells.append(f'<mxCell id="n{i}" value={A(s)} style="text;align=left;fontSize=10;fontColor={LIGHT["muted"]};" vertex="1" parent="1"><mxGeometry x="{x}" y="{y - 14}" width="{f.w - 40}" height="20" as="geometry"/></mxCell>')
    return (f'<mxfile host="app.diagrams.net"><diagram name={A(f.label)}><mxGraphModel dx="{f.w}" dy="{f.h}" grid="1" gridSize="10" page="1" pageWidth="{f.w}" pageHeight="{f.h}"><root>'
            + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>\n")

FIGS = (er_meta, er_tpl, functional, flow_diff, flow_insert)
if __name__ == "__main__":
    import cairosvg, xml.dom.minidom as md
    for build in FIGS:
        f = build()
        s = svg(f, "file")
        (OUT / f"{f.name}.svg").write_text(s, encoding="utf-8")
        cairosvg.svg2png(bytestring=s.encode(), write_to=str(OUT / f"{f.name}.png"), output_width=f.w * 2)
        d = drawio(f); md.parseString(d)
        (OUT / f"{f.name}.drawio").write_text(d, encoding="utf-8")
        (OUT / f"{f.name}.page.svg").write_text(svg(f, "page"), encoding="utf-8")
        print(f.name, "ok")
