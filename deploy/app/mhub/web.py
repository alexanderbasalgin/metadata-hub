"""Веб-интерфейс: четыре экрана. К базам не подключается, работает только через сервисы."""
import datetime as dt
import json
from decimal import Decimal

from flask import Flask, abort, flash, redirect, render_template, request, url_for
from markupsafe import Markup, escape
from psycopg2.extras import Range

from .agent import AgentRegistry
from .catalog import Catalog, CatalogError
from .config import ENV, PAGE_SIZE
from .executor import NO_VALUE_OPERATORS, OPERATORS, ExecError, Executor
from .templates_service import TemplateError, TemplateService

FILTER_ROWS = 3


def create_app(agents=None):
    app = Flask(__name__, template_folder="pages")
    app.secret_key = ENV.get("MH_SECRET", "metadata-hub-local")
    agents = agents or AgentRegistry()
    catalog = Catalog(agents)
    executor = Executor(catalog, agents)
    templates = TemplateService(executor)
    app.extensions["mhub"] = dict(agents=agents, catalog=catalog, executor=executor, templates=templates)

    @app.template_filter("cell")
    def cell(v):
        if v is None:
            return Markup('<span class="null">NULL</span>')
        if isinstance(v, Range):
            if v.isempty:
                return "empty"
            lo = "" if v.lower is None else cell(v.lower)
            hi = "" if v.upper is None else cell(v.upper)
            return Markup(f"{'[' if v.lower_inc else '('}{lo}, {hi}{']' if v.upper_inc else ')'}")
        if isinstance(v, (bytes, memoryview)):
            return Markup(f'<span class="null">двоичные данные, {len(bytes(v))} байт</span>')
        if isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, dt.datetime):
            v = v.isoformat(sep=" ")
        elif isinstance(v, (Decimal, dt.date, dt.time, dt.timedelta)):
            v = str(v)
        s = str(v)
        if len(s) > 120:
            return Markup(f'<span title="{escape(s)}">{escape(s[:117])}…</span>')
        return s

    @app.template_filter("when")
    def when(v):
        return v.astimezone(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M:%S") if v else ""

    @app.context_processor
    def nav():
        def with_args(**changes):
            """Ссылка на эту же страницу с изменёнными параметрами адреса (сортировка, страница)."""
            args = request.args.to_dict()
            args.update(changes)
            args = {k: v for k, v in args.items() if v not in (None, "")}
            return url_for(request.endpoint, **request.view_args, **args)
        return dict(PAGE_SIZE=PAGE_SIZE, with_args=with_args)

    def sidebar(active=None):
        sources = catalog.sources()
        return dict(sources=sources, trees={s["code"]: catalog.tree(s["code"]) for s in sources if s["loaded"]}, active=active)

    # ---------- Просмотр таблиц

    @app.get("/")
    def index():
        return redirect(url_for("browse_home"))

    @app.get("/browse")
    def browse_home():
        return render_template("browse_home.html", **sidebar())

    def read_filters():
        filters, raw = [], []
        for i in range(10):
            col, op, val = request.args.get(f"fc{i}"), request.args.get(f"fo{i}", "="), request.args.get(f"fv{i}", "")
            if col is None:
                continue
            raw.append((col, op, val))
            if col and (val != "" or op in NO_VALUE_OPERATORS):
                filters.append((col, op, val))
        return filters, raw

    @app.get("/browse/<source>/<schema>/<table>")
    def browse(source, schema, table):
        filters, raw = read_filters()
        while len(raw) < FILTER_ROWS:
            raw.append(("", "=", ""))
        sort, desc = request.args.get("sort") or None, request.args.get("desc") == "1"
        page = max(request.args.get("page", 1, type=int), 1)
        ctx = dict(sidebar((source, schema, table)), source=source, schema=schema, table=table, raw_filters=raw,
                   operators=OPERATORS, sort=sort, desc=desc, page=page, info=None, result=None, error=None, field_errors={})
        try:
            info, query, result = executor.select(source, schema, table, filters, sort, desc, page)
            _, tpl_query = executor.build_select(source, schema, table, filters, sort, desc, page=None)
            ctx.update(info=info, query=query, result=result, tpl_query=tpl_query, tpl_params=_params_json(tpl_query, info))
        except ExecError as e:
            ctx.update(error=e.message, field_errors=e.fields)
            try:
                ctx["info"] = executor.describe(source, schema, table)
            except ExecError:
                pass
        return render_template("browse.html", **ctx)

    # ---------- Форма INSERT

    @app.route("/insert/<source>/<schema>/<table>", methods=["GET", "POST"])
    def insert(source, schema, table):
        try:
            info, fields = executor.form(source, schema, table)
        except ExecError as e:
            return render_template("error.html", message=e.message, **sidebar((source, schema, table))), 404
        values, modes = {}, {}
        for f in fields:
            modes[f["name"]] = request.form.get("m:" + f["name"], f["default_mode"])
            values[f["name"]] = request.form.get("v:" + f["name"], "")
        ctx = dict(sidebar((source, schema, table)), info=info, fields=fields, values=values, modes=modes,
                   source=source, schema=schema, table=table, error=None, field_errors={}, result=None, query=None,
                   action=None, tpl_name=request.form.get("tpl_name", ""))
        if request.method == "POST":
            action = ctx["action"] = request.form.get("action", "insert")
            payload = {f["name"]: (modes[f["name"]], values[f["name"]]) for f in fields if not f["generated"]}
            try:
                if action == "template":
                    _, q = executor.build_insert(source, schema, table, payload)
                    tid = templates.save(ctx["tpl_name"], "INSERT", source, schema, table, q.sql, _params(q, info))
                    flash(f"Шаблон «{ctx['tpl_name']}» сохранён")
                    return redirect(url_for("template_view", template_id=tid))
                _, q, result = executor.insert(source, schema, table, payload, dry_run=(action == "check"))
                ctx.update(query=q, result=result)
            except ExecError as e:
                ctx.update(error=e.message, field_errors=e.fields | ({e.field: e.message} if e.field else {}))
            except TemplateError as e:
                ctx.update(error=str(e))
        return render_template("insert.html", **ctx)

    # ---------- Шаблоны

    @app.get("/templates")
    def templates_list():
        return render_template("templates.html", items=templates.list(), history=templates.history(limit=20), **sidebar())

    @app.post("/templates/new")
    def template_new():
        f = request.form
        try:
            tid = templates.save(f.get("name"), f.get("kind"), f.get("source"), f.get("schema"), f.get("table"),
                                 f.get("sql", ""), json.loads(f.get("params") or "[]"))
        except TemplateError as e:
            flash(str(e), "error")
            return redirect(request.referrer or url_for("templates_list"))
        flash(f"Шаблон «{f.get('name').strip()}» сохранён")
        return redirect(url_for("template_view", template_id=tid))

    @app.route("/templates/<int:template_id>", methods=["GET", "POST"])
    def template_view(template_id):
        try:
            tpl = templates.get(template_id)
        except TemplateError as e:
            return render_template("error.html", message=str(e), **sidebar()), 404
        ctx = dict(sidebar((tpl["source_code"], tpl["schema"], tpl["table"])), tpl=tpl, result=None, error=None,
                   run_id=None, info=None, entered={p.position: p.saved_value for p in tpl["params"]})
        if request.method == "POST":
            overrides = {}
            for p in tpl["params"]:
                overrides[p.position] = None if request.form.get(f"n{p.position}") else request.form.get(f"p{p.position}", "")
            ctx["entered"] = overrides
            try:
                run_id, _, info, result = templates.run(template_id, overrides)
                ctx.update(run_id=run_id, info=info, result=result)
            except TemplateError as e:
                ctx["error"] = str(e)
        ctx["history"] = templates.history(template_id, limit=20)
        return render_template("template.html", **ctx)

    @app.post("/templates/<int:template_id>/delete")
    def template_delete(template_id):
        try:
            templates.delete(template_id)
            flash("Шаблон удалён, история запусков сохранена")
        except TemplateError as e:
            flash(str(e), "error")
        return redirect(url_for("templates_list"))

    # ---------- Сверка и diff

    @app.get("/sync")
    def sync_home():
        return render_template("sync.html", runs=catalog.runs(limit=30), **sidebar())

    @app.post("/sync/<source>/<action>")
    def sync_action(source, action):
        try:
            if action == "check":
                run_id, items = catalog.check(source)
                return redirect(url_for("sync_run", run_id=run_id))
            if action == "load":
                run_id, counts = catalog.load(source)
                flash(f"Загружено: схем {counts['schemas']}, таблиц {counts['tables']}, колонок {counts['columns']}, "
                      f"ограничений {counts['constraints']}")
                return redirect(url_for("sync_home"))
            abort(404)
        except CatalogError as e:
            flash(str(e), "error")
            return redirect(url_for("sync_home"))

    @app.get("/sync/run/<int:run_id>")
    def sync_run(run_id):
        try:
            run, items = catalog.run_info(run_id)
        except CatalogError as e:
            return render_template("error.html", message=str(e), **sidebar()), 404
        latest = catalog.runs(run["source_code"], limit=1)
        return render_template("sync_run.html", run=run, items=items, is_latest=bool(latest) and latest[0]["run_id"] == run_id,
                               **sidebar())

    @app.post("/sync/run/<int:run_id>/apply")
    def sync_apply(run_id):
        try:
            n = catalog.apply(run_id)
            flash(f"Отличия применены, изменено объектов: {n}")
        except CatalogError as e:
            flash(str(e), "error")
        return redirect(url_for("sync_run", run_id=run_id))

    return app


def _params(query, info):
    out = []
    for p in query.params:
        col = info.column(p.column)
        out.append(dict(param_name=p.name, column_name=p.column, data_type=p.data_type, saved_value=p.text,
                        is_required=query.kind == "SELECT" or bool(col and col.required)))
    return out


def _params_json(query, info):
    return json.dumps(_params(query, info), ensure_ascii=False)
