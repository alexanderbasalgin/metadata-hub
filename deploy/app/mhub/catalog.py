"""Каталог метаданных: единственная часть, которая читает и пишет хранилище (логин meta_admin).

Загрузка: снимок структуры от агента записывается в хранилище.
Сверка: снимок от агента сравнивается с хранилищем, отличия пишутся в meta.diff_item.
Применение: отличия последней сверки переносятся в хранилище.
Описание таблицы: всё, что нужно исполнителю, берётся только отсюда.
"""
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field

import psycopg2

from .agent import COLUMN_ATTRS, CONSTRAINT_ATTRS, AgentError
from .config import ENV, META_DB, META_PASSWORD_VAR, META_USER


class CatalogError(Exception):
    pass


@dataclass
class Column:
    name: str
    ordinal_position: int
    data_type: str
    udt_name: str
    char_max_length: int | None
    numeric_precision: int | None
    numeric_scale: int | None
    is_nullable: bool
    column_default: str | None
    is_identity: bool
    is_generated: bool

    @property
    def type_label(self):
        if self.char_max_length:
            return f"{self.data_type}({self.char_max_length})"
        if self.udt_name == "numeric" and self.numeric_precision:
            return f"numeric({self.numeric_precision},{self.numeric_scale or 0})"
        if self.data_type in ("USER-DEFINED", "ARRAY"):
            return self.udt_name
        return self.data_type

    @property
    def required(self):
        """Обязательна в форме INSERT: NOT NULL и БД сама значение не подставит."""
        return not self.is_nullable and self.column_default is None and not self.is_identity and not self.is_generated


@dataclass
class Constraint:
    name: str
    type: str
    columns: list
    ref_table: str | None = None      # «схема.таблица» родителя для FK
    ref_columns: list = field(default_factory=list)
    update_rule: str | None = None
    delete_rule: str | None = None
    check_clause: str | None = None

    def describe(self):
        cols = ", ".join(self.columns)
        if self.type == "FOREIGN KEY":
            return f"({cols}) → {self.ref_table} ({', '.join(self.ref_columns)})"
        if self.type == "CHECK":
            return self.check_clause
        return f"({cols})"


@dataclass
class TableInfo:
    source_code: str
    source_title: str
    credential_ref: str
    schema: str
    table: str
    columns: list
    constraints: list

    @property
    def path(self):
        return f"{self.schema}.{self.table}"

    def column(self, name):
        for c in self.columns:
            if c.name == name:
                return c
        return None

    def by_type(self, kind):
        return [k for k in self.constraints if k.type == kind]

    @property
    def primary_key(self):
        pk = self.by_type("PRIMARY KEY")
        return pk[0].columns if pk else []

    def constraint(self, name):
        for k in self.constraints:
            if k.name == name:
                return k
        return None

    def marks(self, column_name):
        """Пометки колонки для заголовка: PK, FK, UQ."""
        out = []
        for kind, mark in (("PRIMARY KEY", "PK"), ("FOREIGN KEY", "FK"), ("UNIQUE", "UQ")):
            if any(column_name in k.columns for k in self.by_type(kind)) and mark not in out:
                out.append(mark)
        return out


def diff_snapshots(stored, live):
    """Сравнивает два снимка. Возвращает список отличий:
    (вид объекта, путь, ADDED/REMOVED/CHANGED, атрибут, значение у нас, значение в источнике).

    Для добавленной или удалённой таблицы колонки и ключи отдельно не перечисляются.
    """
    items = []
    for sc in sorted(set(stored) | set(live)):
        if sc not in live:
            items.append(("SCHEMA", sc, "REMOVED", None, None, None)); continue
        if sc not in stored:
            items.append(("SCHEMA", sc, "ADDED", None, None, None)); continue
        for tb in sorted(set(stored[sc]) | set(live[sc])):
            path = f"{sc}.{tb}"
            if tb not in live[sc]:
                items.append(("TABLE", path, "REMOVED", None, None, None)); continue
            if tb not in stored[sc]:
                items.append(("TABLE", path, "ADDED", None, None, None)); continue
            for kind, key, attrs in (("COLUMN", "columns", COLUMN_ATTRS), ("CONSTRAINT", "constraints", CONSTRAINT_ATTRS)):
                s_objs, l_objs = stored[sc][tb][key], live[sc][tb][key]
                for name in sorted(set(s_objs) | set(l_objs)):
                    p = f"{path}.{name}"
                    if name not in l_objs:
                        items.append((kind, p, "REMOVED", None, None, None))
                    elif name not in s_objs:
                        items.append((kind, p, "ADDED", None, None, None))
                    else:
                        for a in attrs:
                            sv, lv = s_objs[name].get(a), l_objs[name].get(a)
                            if sv != lv:
                                items.append((kind, p, "CHANGED", a, _text(sv), _text(lv)))
    return items


def _text(v):
    if v is None:
        return None
    if isinstance(v, list):
        return ", ".join(v)
    if isinstance(v, bool):
        return "да" if v else "нет"
    return str(v)


class Catalog:
    def __init__(self, agents):
        self.agents = agents
        self._cache = {}
        self._busy = set()
        self._lock = threading.Lock()

    # ---------- подключение к хранилищу

    @contextmanager
    def _db(self):
        conn = psycopg2.connect(user=META_USER, password=ENV[META_PASSWORD_VAR], connect_timeout=10,
                                application_name="mhub-catalog", **META_DB.params())
        try:
            with conn, conn.cursor() as cur:
                yield cur
        finally:
            conn.close()

    @contextmanager
    def _exclusive(self, code):
        with self._lock:
            if code in self._busy:
                raise CatalogError(f"для источника {code} уже идёт загрузка или применение, подождите")
            self._busy.add(code)
        try:
            yield
        finally:
            with self._lock:
                self._busy.discard(code)
                for key in [k for k in self._cache if k[0] == code]:
                    del self._cache[key]

    # ---------- чтение для интерфейса и исполнителя

    def sources(self):
        """Источники из хранилища и из настроек. Не загруженный источник тоже виден, чтобы его можно было загрузить."""
        with self._db() as cur:
            cur.execute("""
                SELECT o.source_code, o.title, o.credential_ref,
                       (SELECT count(*) FROM meta.db_schema s WHERE s.source_id = o.source_id),
                       (SELECT count(*) FROM meta.db_table t JOIN meta.db_schema s USING (schema_id) WHERE s.source_id = o.source_id),
                       r.run_kind, r.status, r.finished_at
                FROM meta.source o
                LEFT JOIN LATERAL (SELECT run_kind, status, finished_at FROM meta.sync_run x
                                   WHERE x.source_id = o.source_id ORDER BY started_at DESC LIMIT 1) r ON TRUE
                WHERE o.is_active ORDER BY o.source_id""")
            rows = {r[0]: dict(code=r[0], title=r[1], credential_ref=r[2], schemas=r[3], tables=r[4],
                               last_kind=r[5], last_status=r[6], last_at=r[7], loaded=True) for r in cur.fetchall()}
        # показываются только источники из настроек: у выведенного источника нет агента
        configured = {cfg.code: cfg for cfg in self.agents.configs()}
        for code, cfg in configured.items():
            rows.setdefault(code, dict(code=code, title=cfg.title, credential_ref=code, schemas=0, tables=0,
                                       last_kind=None, last_status=None, last_at=None, loaded=False))
        return [r for code, r in rows.items() if code in configured]

    def tree(self, source_code):
        with self._db() as cur:
            cur.execute("""
                SELECT s.schema_name, t.table_name, count(c.column_id)
                FROM meta.source o JOIN meta.db_schema s USING (source_id) JOIN meta.db_table t USING (schema_id)
                LEFT JOIN meta.db_column c USING (table_id)
                WHERE o.source_code = %s GROUP BY 1, 2 ORDER BY 1, 2""", (source_code,))
            tree = {}
            for sc, tb, n in cur.fetchall():
                tree.setdefault(sc, []).append((tb, n))
            return tree

    def describe(self, source_code, schema, table):
        key = (source_code, schema, table)
        if key in self._cache:
            return self._cache[key]
        with self._db() as cur:
            cur.execute("""
                SELECT o.source_code, o.title, o.credential_ref, t.table_id
                FROM meta.source o JOIN meta.db_schema s USING (source_id) JOIN meta.db_table t USING (schema_id)
                WHERE o.source_code = %s AND s.schema_name = %s AND t.table_name = %s""", key)
            row = cur.fetchone()
            if row is None:
                raise CatalogError(f"таблицы {schema}.{table} источника {source_code} нет в каталоге, выполните сверку")
            code, title, cred, table_id = row
            cur.execute(f"""SELECT column_name, {', '.join(COLUMN_ATTRS)} FROM meta.db_column
                            WHERE table_id = %s ORDER BY ordinal_position""", (table_id,))
            columns = [Column(*r) for r in cur.fetchall()]
            cur.execute("""
                SELECT k.constraint_name, k.constraint_type, rs.schema_name || '.' || rt.table_name,
                       k.update_rule, k.delete_rule, k.check_clause,
                       coalesce(array_agg(c.column_name ORDER BY cc.position) FILTER (WHERE c.column_id IS NOT NULL), '{}'),
                       coalesce(array_agg(rc.column_name ORDER BY cc.position) FILTER (WHERE rc.column_id IS NOT NULL), '{}')
                FROM meta.db_constraint k
                LEFT JOIN meta.db_table rt ON rt.table_id = k.ref_table_id
                LEFT JOIN meta.db_schema rs ON rs.schema_id = rt.schema_id
                LEFT JOIN meta.constraint_column cc USING (constraint_id)
                LEFT JOIN meta.db_column c ON c.column_id = cc.column_id
                LEFT JOIN meta.db_column rc ON rc.column_id = cc.ref_column_id
                WHERE k.table_id = %s
                GROUP BY k.constraint_id, rs.schema_name, rt.table_name ORDER BY
                    array_position(ARRAY['PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY', 'CHECK']::varchar[], k.constraint_type),
                    k.constraint_name""", (table_id,))
            constraints = [Constraint(name=r[0], type=r[1], ref_table=r[2], update_rule=r[3], delete_rule=r[4],
                                      check_clause=r[5], columns=list(r[6]), ref_columns=list(r[7])) for r in cur.fetchall()]
        info = TableInfo(code, title, cred, schema, table, columns, constraints)
        self._cache[key] = info
        return info

    def stored_snapshot(self, cur, source_id):
        """Снимок из хранилища в том же виде, что возвращает агент."""
        snap = {}
        cur.execute("""SELECT s.schema_name, t.table_name FROM meta.db_schema s LEFT JOIN meta.db_table t USING (schema_id)
                       WHERE s.source_id = %s""", (source_id,))
        for sc, tb in cur.fetchall():
            snap.setdefault(sc, {})
            if tb is not None:
                snap[sc][tb] = {"columns": {}, "constraints": {}}
        cur.execute(f"""SELECT s.schema_name, t.table_name, c.column_name, {', '.join('c.' + a for a in COLUMN_ATTRS)}
                        FROM meta.db_column c JOIN meta.db_table t USING (table_id) JOIN meta.db_schema s USING (schema_id)
                        WHERE s.source_id = %s""", (source_id,))
        for sc, tb, name, *attrs in cur.fetchall():
            snap[sc][tb]["columns"][name] = dict(zip(COLUMN_ATTRS, attrs))
        cur.execute("""
            SELECT s.schema_name, t.table_name, k.constraint_name, k.constraint_type,
                   rs.schema_name || '.' || rt.table_name, k.update_rule, k.delete_rule, k.check_clause,
                   coalesce(array_agg(c.column_name::text ORDER BY cc.position) FILTER (WHERE c.column_id IS NOT NULL), '{}'),
                   coalesce(array_agg(rc.column_name::text ORDER BY cc.position) FILTER (WHERE rc.column_id IS NOT NULL), '{}')
            FROM meta.db_constraint k JOIN meta.db_table t USING (table_id) JOIN meta.db_schema s USING (schema_id)
            LEFT JOIN meta.db_table rt ON rt.table_id = k.ref_table_id
            LEFT JOIN meta.db_schema rs ON rs.schema_id = rt.schema_id
            LEFT JOIN meta.constraint_column cc USING (constraint_id)
            LEFT JOIN meta.db_column c ON c.column_id = cc.column_id
            LEFT JOIN meta.db_column rc ON rc.column_id = cc.ref_column_id
            WHERE s.source_id = %s GROUP BY k.constraint_id, s.schema_name, t.table_name, rs.schema_name, rt.table_name""",
                    (source_id,))
        for sc, tb, name, kind, ref, up, de, chk, cols, rcols in cur.fetchall():
            snap[sc][tb]["constraints"][name] = {"type": kind, "ref_table": ref, "update_rule": up, "delete_rule": de,
                                                 "check_clause": chk, "columns": list(cols), "ref_columns": list(rcols)}
        return snap

    # ---------- загрузка

    def _source_row(self, cur, code):
        cfg = next((c for c in self.agents.configs() if c.code == code), None)
        if cfg is None:
            raise CatalogError(f"неизвестный источник {code}")
        cur.execute("""
            INSERT INTO meta.source (source_code, title, host, port, db_name, credential_ref)
            VALUES (%s, %s, '127.0.0.1', %s, %s, %s)
            ON CONFLICT (source_code) DO UPDATE SET title = EXCLUDED.title
            RETURNING source_id, credential_ref""",
                    (code, cfg.title, cfg.published_port, cfg.address.dbname, code))
        return cur.fetchone()

    def _start_run(self, code, kind):
        with self._db() as cur:
            source_id, cred = self._source_row(cur, code)
            cur.execute("INSERT INTO meta.sync_run (source_id, run_kind) VALUES (%s, %s) RETURNING run_id", (source_id, kind))
            return source_id, cred, cur.fetchone()[0]

    def _fail_run(self, run_id, error):
        with self._db() as cur:
            cur.execute("UPDATE meta.sync_run SET status = 'FAILED', finished_at = now(), error_text = %s WHERE run_id = %s",
                        (str(error)[:2000], run_id))

    def load(self, code):
        """Полная загрузка: старый снимок источника заменяется новым в одной транзакции."""
        with self._exclusive(code):
            source_id, cred, run_id = self._start_run(code, "LOAD")
            try:
                live = self.agents.get(cred).snapshot()
                with self._db() as cur:
                    cur.execute("DELETE FROM meta.db_schema WHERE source_id = %s", (source_id,))
                    counts = self._insert_snapshot(cur, source_id, live)
                    cur.execute("UPDATE meta.sync_run SET status = 'APPLIED', finished_at = now() WHERE run_id = %s", (run_id,))
            except (AgentError, psycopg2.Error, KeyError) as e:
                self._fail_run(run_id, e)
                raise CatalogError(f"загрузка {code} не удалась: {e}") from e
            return run_id, counts

    def _insert_snapshot(self, cur, source_id, snap, only=None):
        """Записывает схемы, таблицы, колонки и ограничения. only: множество (схема, таблица) для частичной записи."""
        counts = dict(schemas=0, tables=0, columns=0, constraints=0)
        schema_ids, table_ids, column_ids = self._ids(cur, source_id)
        for sc in sorted(snap):
            if sc not in schema_ids:
                cur.execute("INSERT INTO meta.db_schema (source_id, schema_name) VALUES (%s, %s) RETURNING schema_id", (source_id, sc))
                schema_ids[sc] = cur.fetchone()[0]; counts["schemas"] += 1
            for tb in sorted(snap[sc]):
                if (sc, tb) in table_ids or (only is not None and (sc, tb) not in only):
                    continue
                cur.execute("INSERT INTO meta.db_table (schema_id, table_name) VALUES (%s, %s) RETURNING table_id", (schema_ids[sc], tb))
                table_ids[sc, tb] = cur.fetchone()[0]; counts["tables"] += 1
                for name, col in snap[sc][tb]["columns"].items():
                    column_ids[sc, tb, name] = self._insert_column(cur, table_ids[sc, tb], name, col); counts["columns"] += 1
        # ограничения после всех таблиц: FK может ссылаться на только что добавленную таблицу
        for sc in snap:
            for tb in snap[sc]:
                if only is not None and (sc, tb) not in only:
                    continue
                for name, k in snap[sc][tb]["constraints"].items():
                    self._insert_constraint(cur, table_ids, column_ids, sc, tb, name, k); counts["constraints"] += 1
        return counts

    @staticmethod
    def _ids(cur, source_id):
        cur.execute("SELECT schema_name, schema_id FROM meta.db_schema WHERE source_id = %s", (source_id,))
        schema_ids = dict(cur.fetchall())
        cur.execute("""SELECT s.schema_name, t.table_name, t.table_id FROM meta.db_table t JOIN meta.db_schema s USING (schema_id)
                       WHERE s.source_id = %s""", (source_id,))
        table_ids = {(r[0], r[1]): r[2] for r in cur.fetchall()}
        cur.execute("""SELECT s.schema_name, t.table_name, c.column_name, c.column_id FROM meta.db_column c
                       JOIN meta.db_table t USING (table_id) JOIN meta.db_schema s USING (schema_id) WHERE s.source_id = %s""",
                    (source_id,))
        column_ids = {(r[0], r[1], r[2]): r[3] for r in cur.fetchall()}
        return schema_ids, table_ids, column_ids

    @staticmethod
    def _insert_column(cur, table_id, name, col):
        cur.execute(f"""INSERT INTO meta.db_column (table_id, column_name, {', '.join(COLUMN_ATTRS)})
                        VALUES (%s, %s, {', '.join(['%s'] * len(COLUMN_ATTRS))}) RETURNING column_id""",
                    (table_id, name, *(col[a] for a in COLUMN_ATTRS)))
        return cur.fetchone()[0]

    @staticmethod
    def _insert_constraint(cur, table_ids, column_ids, sc, tb, name, k):
        ref = tuple(k["ref_table"].split(".", 1)) if k["ref_table"] else None
        cur.execute("""INSERT INTO meta.db_constraint (table_id, constraint_name, constraint_type, ref_table_id,
                                                       update_rule, delete_rule, check_clause)
                       VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING constraint_id""",
                    (table_ids[sc, tb], name, k["type"], table_ids[ref] if ref else None,
                     k["update_rule"], k["delete_rule"], k["check_clause"]))
        cid = cur.fetchone()[0]
        for i, col in enumerate(k["columns"], 1):
            ref_col = column_ids[(*ref, k["ref_columns"][i - 1])] if ref else None
            cur.execute("INSERT INTO meta.constraint_column (constraint_id, position, column_id, ref_column_id) VALUES (%s, %s, %s, %s)",
                        (cid, i, column_ids[sc, tb, col], ref_col))

    # ---------- сверка и diff

    def check(self, code):
        """Сверка: итог SAME или DIFF, каждое отличие отдельной строкой meta.diff_item."""
        with self._db() as cur:
            cur.execute("SELECT 1 FROM meta.source WHERE source_code = %s", (code,))
            if cur.fetchone() is None:
                raise CatalogError(f"источник {code} ещё не загружен, сначала выполните загрузку")
        source_id, cred, run_id = self._start_run(code, "CHECK")
        try:
            live = self.agents.get(cred).snapshot()
            with self._db() as cur:
                items = diff_snapshots(self.stored_snapshot(cur, source_id), live)
                for it in items:
                    cur.execute("""INSERT INTO meta.diff_item (run_id, object_kind, object_path, change_kind, attribute,
                                                               stored_value, live_value) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                                (run_id, *it))
                cur.execute("UPDATE meta.sync_run SET status = %s, finished_at = now() WHERE run_id = %s",
                            ("DIFF" if items else "SAME", run_id))
        except (AgentError, psycopg2.Error) as e:
            self._fail_run(run_id, e)
            raise CatalogError(f"сверка {code} не удалась: {e}") from e
        return run_id, items

    def runs(self, code=None, limit=30, run_id=None):
        with self._db() as cur:
            cur.execute("""
                SELECT r.run_id, o.source_code, o.title, r.run_kind, r.status, r.started_at, r.finished_at, r.error_text,
                       (SELECT count(*) FROM meta.diff_item d WHERE d.run_id = r.run_id)
                FROM meta.sync_run r JOIN meta.source o USING (source_id)
                WHERE (%(code)s::text IS NULL OR o.source_code = %(code)s)
                  AND (%(run)s::bigint IS NULL OR r.run_id = %(run)s)
                ORDER BY r.started_at DESC, r.run_id DESC LIMIT %(limit)s""", dict(code=code, limit=limit, run=run_id))
            keys = ("run_id", "source_code", "title", "run_kind", "status", "started_at", "finished_at", "error_text", "diffs")
            return [dict(zip(keys, r)) for r in cur.fetchall()]

    def run_info(self, run_id):
        runs = self.runs(run_id=run_id)
        if not runs:
            raise CatalogError(f"запуска {run_id} нет")
        with self._db() as cur:
            cur.execute("""SELECT object_kind, object_path, change_kind, attribute, stored_value, live_value
                           FROM meta.diff_item WHERE run_id = %s ORDER BY diff_id""", (run_id,))
            return runs[0], cur.fetchall()

    def apply(self, run_id):
        """Переносит отличия сверки в хранилище. Только для последней сверки и если источник с тех пор не менялся."""
        run, stored_items = self.run_info(run_id)
        code = run["source_code"]
        if run["run_kind"] != "CHECK" or run["status"] != "DIFF":
            raise CatalogError("применить можно только сверку с найденными отличиями")
        with self._exclusive(code):
            with self._db() as cur:
                cur.execute("""SELECT r.run_id, o.source_id, o.credential_ref FROM meta.sync_run r JOIN meta.source o USING (source_id)
                               WHERE o.source_code = %s ORDER BY r.started_at DESC, r.run_id DESC LIMIT 1""", (code,))
                last_id, source_id, cred = cur.fetchone()
            if last_id != run_id:
                raise CatalogError("после этой сверки были другие запуски, выполните сверку заново")
            live = self.agents.get(cred).snapshot()
            with self._db() as cur:
                stored = self.stored_snapshot(cur, source_id)
                items = diff_snapshots(stored, live)
                if sorted(map(tuple, stored_items)) != sorted(items):
                    raise CatalogError("структура источника изменилась после сверки, выполните сверку заново")
                changed = self._apply_items(cur, source_id, items, live)
                cur.execute("UPDATE meta.sync_run SET status = 'APPLIED', finished_at = now() WHERE run_id = %s", (run_id,))
        return changed

    def _apply_items(self, cur, source_id, items, live):
        """Порядок: удаления, затем изменения, затем добавления. Всё в одной транзакции вызывающего."""
        schema_ids, table_ids, column_ids = self._ids(cur, source_id)
        constraint_ids = {}
        cur.execute("""SELECT s.schema_name, t.table_name, k.constraint_name, k.constraint_id FROM meta.db_constraint k
                       JOIN meta.db_table t USING (table_id) JOIN meta.db_schema s USING (schema_id) WHERE s.source_id = %s""",
                    (source_id,))
        for sc, tb, name, cid in cur.fetchall():
            constraint_ids[sc, tb, name] = cid

        def split(path, n):
            sc, rest = path.split(".", 1)
            if n == 2:
                return sc, rest
            tb, name = rest.split(".", 1)
            return sc, tb, name

        new_tables, readd = set(), []
        done = 0
        # 1. удаления и изменённые ограничения (их проще пересоздать)
        for kind, path, change, attr, *_ in items:
            if change == "REMOVED" or (kind == "CONSTRAINT" and change == "CHANGED"):
                if kind == "SCHEMA":
                    cur.execute("DELETE FROM meta.db_schema WHERE schema_id = %s", (schema_ids[path],))
                elif kind == "TABLE":
                    cur.execute("DELETE FROM meta.db_table WHERE table_id = %s", (table_ids[split(path, 2)],))
                elif kind == "COLUMN":
                    cur.execute("DELETE FROM meta.db_column WHERE column_id = %s", (column_ids[split(path, 3)],))
                elif split(path, 3) in constraint_ids:
                    cur.execute("DELETE FROM meta.db_constraint WHERE constraint_id = %s", (constraint_ids.pop(split(path, 3)),))
                    if change == "CHANGED":
                        readd.append(split(path, 3))
                done += change == "REMOVED"
        # 2. изменённые атрибуты колонок
        for kind, path, change, attr, *_ in items:
            if kind == "COLUMN" and change == "CHANGED":
                sc, tb, name = split(path, 3)
                cur.execute(f"UPDATE meta.db_column SET {attr} = %s WHERE column_id = %s",
                            (live[sc][tb]["columns"][name][attr], column_ids[sc, tb, name]))
                done += 1
        # 3. добавления: схемы и таблицы целиком, затем колонки, затем ограничения
        for kind, path, change, *_ in items:
            if change != "ADDED":
                continue
            if kind == "SCHEMA":
                new_tables |= {(path, tb) for tb in live[path]}
            elif kind == "TABLE":
                new_tables.add(split(path, 2))
        if new_tables:
            self._insert_snapshot(cur, source_id, {sc: {tb: live[sc][tb] for (s, tb) in new_tables if s == sc}
                                                   for sc in {s for s, _ in new_tables}}, only=new_tables)
            done += len(new_tables)
            schema_ids, table_ids, column_ids = self._ids(cur, source_id)
        for kind, path, change, *_ in items:
            if kind == "COLUMN" and change == "ADDED":
                sc, tb, name = split(path, 3)
                column_ids[sc, tb, name] = self._insert_column(cur, table_ids[sc, tb], name, live[sc][tb]["columns"][name])
                done += 1
        for kind, path, change, *_ in items:
            if kind == "CONSTRAINT" and change == "ADDED":
                readd.append(split(path, 3))
        for sc, tb, name in dict.fromkeys(readd):
            self._insert_constraint(cur, table_ids, column_ids, sc, tb, name, live[sc][tb]["constraints"][name])
            done += 1
        return done
