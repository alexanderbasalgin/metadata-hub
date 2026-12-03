"""Сервис шаблонов: единственная часть, которая подключается к БД шаблонов (логин tpl_admin).

Хранит запросы с параметрами, запускает их через исполнитель и ведёт историю запусков.
"""
import json
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg2

from .config import ENV, TEMPLATES_DB, TEMPLATES_PASSWORD_VAR, TEMPLATES_USER
from .executor import ExecError, check_single_statement


class TemplateError(Exception):
    pass


@dataclass
class TemplateParam:
    position: int
    param_name: str
    column_name: str
    data_type: str
    is_required: bool
    saved_value: str | None


class TemplateService:
    def __init__(self, executor):
        self.executor = executor

    @contextmanager
    def _db(self):
        conn = psycopg2.connect(user=TEMPLATES_USER, password=ENV[TEMPLATES_PASSWORD_VAR], connect_timeout=10,
                                application_name="mhub-templates", **TEMPLATES_DB.params())
        try:
            with conn, conn.cursor() as cur:
                yield cur
        finally:
            conn.close()

    def list(self, source=None, schema=None, table=None):
        with self._db() as cur:
            cur.execute("""
                SELECT t.template_id, t.template_name, t.template_kind, t.source_code, t.schema_name, t.table_name,
                       t.updated_at, r.status, r.started_at, (SELECT count(*) FROM tpl.template_run x WHERE x.template_id = t.template_id)
                FROM tpl.template t
                LEFT JOIN LATERAL (SELECT status, started_at FROM tpl.template_run x WHERE x.template_id = t.template_id
                                   ORDER BY started_at DESC, run_id DESC LIMIT 1) r ON TRUE
                WHERE (%(s)s::text IS NULL OR t.source_code = %(s)s) AND (%(sc)s::text IS NULL OR t.schema_name = %(sc)s)
                  AND (%(t)s::text IS NULL OR t.table_name = %(t)s)
                ORDER BY t.updated_at DESC""", dict(s=source, sc=schema, t=table))
            keys = ("template_id", "name", "kind", "source_code", "schema", "table", "updated_at", "last_status", "last_run", "runs")
            return [dict(zip(keys, r)) for r in cur.fetchall()]

    def get(self, template_id):
        with self._db() as cur:
            cur.execute("""SELECT template_id, template_name, template_kind, source_code, schema_name, table_name, sql_text,
                                  created_at, updated_at FROM tpl.template WHERE template_id = %s""", (template_id,))
            row = cur.fetchone()
            if row is None:
                raise TemplateError(f"шаблона {template_id} нет")
            keys = ("template_id", "name", "kind", "source_code", "schema", "table", "sql_text", "created_at", "updated_at")
            tpl = dict(zip(keys, row))
            cur.execute("""SELECT position, param_name, column_name, data_type, is_required, saved_value
                           FROM tpl.template_param WHERE template_id = %s ORDER BY position""", (template_id,))
            tpl["params"] = [TemplateParam(*r) for r in cur.fetchall()]
            return tpl

    def history(self, template_id=None, limit=50):
        with self._db() as cur:
            cur.execute("""
                SELECT r.run_id, r.template_id, t.template_name, r.executed_sql, r.param_values, r.started_at, r.finished_at,
                       r.status, r.rows_affected, r.error_text
                FROM tpl.template_run r LEFT JOIN tpl.template t USING (template_id)
                WHERE %(id)s::bigint IS NULL OR r.template_id = %(id)s
                ORDER BY r.started_at DESC, r.run_id DESC LIMIT %(limit)s""", dict(id=template_id, limit=limit))
            keys = ("run_id", "template_id", "name", "executed_sql", "param_values", "started_at", "finished_at",
                    "status", "rows", "error_text")
            return [dict(zip(keys, r)) for r in cur.fetchall()]

    def save(self, name, kind, source, schema, table, sql_text, params, template_id=None):
        """params: список dict(param_name, column_name, data_type, is_required, saved_value) в порядке мест %s.

        Шаблон и параметры сохраняются в одной транзакции.
        """
        name = (name or "").strip()
        if not name:
            raise TemplateError("введите имя шаблона")
        if kind not in ("SELECT", "INSERT"):
            raise TemplateError("тип шаблона SELECT или INSERT")
        try:
            check_single_statement(sql_text, kind)
            info = self.executor.describe(source, schema, table)
        except ExecError as e:
            raise TemplateError(e.message) from e
        missing = [p["column_name"] for p in params if info.column(p["column_name"]) is None]
        if missing:
            raise TemplateError(f"колонок {', '.join(missing)} нет в таблице {info.path}")
        try:
            with self._db() as cur:
                if template_id is None:
                    cur.execute("""INSERT INTO tpl.template (template_name, template_kind, source_code, schema_name, table_name, sql_text)
                                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING template_id""",
                                (name, kind, source, schema, table, sql_text.strip()))
                    template_id = cur.fetchone()[0]
                else:
                    cur.execute("""UPDATE tpl.template SET template_name = %s, template_kind = %s, source_code = %s,
                                          schema_name = %s, table_name = %s, sql_text = %s, updated_at = now()
                                   WHERE template_id = %s""", (name, kind, source, schema, table, sql_text.strip(), template_id))
                    if cur.rowcount == 0:
                        raise TemplateError(f"шаблона {template_id} нет")
                    cur.execute("DELETE FROM tpl.template_param WHERE template_id = %s", (template_id,))
                for i, p in enumerate(params, 1):
                    cur.execute("""INSERT INTO tpl.template_param (template_id, position, param_name, column_name, data_type,
                                                                  is_required, saved_value) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                                (template_id, i, p["param_name"][:63], p["column_name"], p["data_type"][:63],
                                 bool(p.get("is_required")), p.get("saved_value")))
        except psycopg2.errors.UniqueViolation:
            raise TemplateError(f"шаблон с именем «{name}» уже есть") from None
        except psycopg2.errors.CheckViolation:
            raise TemplateError(f"текст запроса не начинается с {kind}") from None
        return template_id

    def delete(self, template_id):
        with self._db() as cur:
            cur.execute("DELETE FROM tpl.template WHERE template_id = %s", (template_id,))
            if cur.rowcount == 0:
                raise TemplateError(f"шаблона {template_id} нет")

    def run(self, template_id, overrides=None):
        """Запуск: значение параметра из overrides, иначе сохранённое. Запуск пишется в историю до выполнения."""
        tpl = self.get(template_id)
        overrides = overrides or {}
        values = []
        for p in tpl["params"]:
            v = overrides.get(p.position, p.saved_value)
            if v is None and p.is_required:
                raise TemplateError(f"параметр {p.param_name} обязателен")
            values.append((p.column_name, v))
        param_json = json.dumps({p.param_name: v for p, (_, v) in zip(tpl["params"], values)}, ensure_ascii=False)
        with self._db() as cur:
            cur.execute("""INSERT INTO tpl.template_run (template_id, executed_sql, param_values) VALUES (%s, %s, %s)
                           RETURNING run_id""", (template_id, tpl["sql_text"], param_json))
            run_id = cur.fetchone()[0]
        try:
            info, result = self.executor.run_template(tpl["kind"], tpl["source_code"], tpl["schema"], tpl["table"],
                                                      tpl["sql_text"], values)
        except ExecError as e:
            msg = e.message + ("".join(f"; {v}" for v in e.fields.values()) if e.fields else "")
            self._finish(run_id, "FAILED", None, msg)
            raise TemplateError(msg) from e
        self._finish(run_id, "OK", result.rowcount, None)
        return run_id, tpl, info, result

    def _finish(self, run_id, status, rows, error):
        with self._db() as cur:
            cur.execute("""UPDATE tpl.template_run SET status = %s, finished_at = now(), rows_affected = %s, error_text = %s
                           WHERE run_id = %s""", (status, rows, error, run_id))
