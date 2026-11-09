"""Строит ER-диаграммы и функциональную схему в SVG, PNG и .drawio.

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
    f.box("ui_tpl", ix, 80, iw, 70, "Шаблоны", ["сохранить, выбрать,", "запустить"], "screen")
    f.box("ui_view", ix, 210, iw, 70, "Просмотр таблиц", ["схема и строки"], "screen")
    f.box("ui_ins", ix, 300, iw, 70, "Форма INSERT", ["поля строятся по схеме"], "screen")
    f.box("ui_chk", ix, 450, iw, 70, "Сверка и diff", ["отчёт, применить"], "screen")
    mx, mw = 370, 250
    f.box("tpl", mx, 70, mw, 90, "Сервис шаблонов", ["хранит запросы и параметры,", "ведёт историю запусков"])
    f.box("exec", mx, 220, mw, 130, "Исполнитель запросов", ["берёт схему из хранилища,", "проверяет значения,", "собирает SELECT и INSERT", "с параметрами"])
    f.box("cat", mx, 420, mw, 130, "Каталог метаданных", ["загрузка: внешняя БД → хранилище", "сверка: одинаково или нет", "diff: что именно отличается,", "применение отличий"])
    f.box("tpldb", 770, 70, 210, 90, "БД шаблонов", ["схема tpl, свой логин"], "store")
    f.box("metadb", mx, 610, mw, 70, "Хранилище метаданных", ["схема meta, свой логин"], "store")
    f.box("agents", 770, 200, 210, 350, "Агенты источников", ["по одному на внешнюю БД"], "group")
    names = (("Авиаперевозки", "10,7 млн записей"), ("AdventureWorks", "759 тыс. записей"), ("TPC-H", "433 тыс. записей"))
    for i, (n, c) in enumerate(names):
        y = 262 + i * 96
        f.box(f"ag{i}", 786, y, 178, 80, f"Агент {i + 1}", ["только свои креды:", "роль чтения и роль записи"], "agent")
        f.box(f"db{i}", 1070, y, 180, 80, n, [c, "свой логин и пароль"], "store")
        f.edge(f"ag{i}", f"db{i}", [(964, y + 40), (1070, y + 40)], "своя роль", (1022, y + 26), None, "arrow")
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
        key = "accent" if e["accent"] else "ink" if f.name == "functional" else "line"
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

FIGS = (er_meta, er_tpl, functional)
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
