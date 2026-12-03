"""Агент источника: единственная часть системы, которая подключается к внешней БД.

У агента две роли своей БД: чтение (_ro) и запись (_rw). Паролей других БД он не знает.
"""
import threading
import time
from dataclasses import dataclass, field

import psycopg2

from .config import SOURCES, STATEMENT_TIMEOUT_MS

SYSTEM_SCHEMAS = ("pg_catalog", "information_schema", "pg_toast", "public")
CONSTRAINT_KIND = {"p": "PRIMARY KEY", "u": "UNIQUE", "f": "FOREIGN KEY", "c": "CHECK"}
FK_RULE = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}


class AgentError(Exception):
    """Ошибка источника. pgcode и constraint нужны исполнителю для понятного сообщения."""

    def __init__(self, message, pgcode=None, constraint=None, column=None, detail=None):
        super().__init__(message)
        self.message, self.pgcode, self.constraint, self.column, self.detail = message, pgcode, constraint, column, detail


@dataclass
class QueryResult:
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    rowcount: int = 0
    truncated: bool = False   # строк было больше, чем max_rows
    elapsed_ms: int = 0
    committed: bool = True


class Agent:
    def __init__(self, cfg):
        self.cfg = cfg
        self._conns = {}
        self._lock = threading.Lock()

    def _connect(self, mode):
        user, password = self.cfg.credentials(mode)
        try:
            conn = psycopg2.connect(user=user, password=password, connect_timeout=10,
                                    application_name=f"mhub-agent-{self.cfg.code}",
                                    options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
                                    **self.cfg.address.params())
        except psycopg2.OperationalError as e:
            raise AgentError(f"источник {self.cfg.title} недоступен: {str(e).strip().splitlines()[0]}") from e
        conn.set_session(readonly=(mode == "read"), autocommit=False)
        return conn

    def _conn(self, mode):
        conn = self._conns.get(mode)
        if conn is None or conn.closed:
            conn = self._conns[mode] = self._connect(mode)
        return conn

    def run(self, mode, sql, params=(), max_rows=None, commit=True):
        """Выполняет один запрос. mode: 'read' (роль _ro, READ ONLY) или 'write' (роль _rw).

        При commit=False запись откатывается: так проверяется вставка без изменения данных.
        """
        if mode not in ("read", "write"):
            raise ValueError(mode)
        with self._lock:
            for attempt in (1, 2):
                conn = self._conn(mode)
                started = time.monotonic()
                try:
                    result = self._execute(conn, mode, sql, params, max_rows)
                    if mode == "write" and commit:
                        conn.commit()
                    else:
                        conn.rollback()
                        result.committed = mode == "read"
                    result.elapsed_ms = int((time.monotonic() - started) * 1000)
                    return result
                except psycopg2.Error as e:
                    if e.pgcode is None and isinstance(e, (psycopg2.OperationalError, psycopg2.InterfaceError)):
                        # подключение оборвалось. Чтение повторяем один раз, запись нет:
                        # неизвестно, успела ли БД её выполнить
                        self._drop(mode)
                        if mode == "read" and attempt == 1:
                            continue
                        raise AgentError(f"источник {self.cfg.title} недоступен: "
                                         f"{str(e).strip().splitlines()[0] if str(e).strip() else 'связь прервана'}") from e
                    try:
                        conn.rollback()
                    except psycopg2.Error:
                        self._drop(mode)
                    d = e.diag
                    message = d.message_primary or str(e).strip()
                    if e.pgcode == "57014":
                        message = f"запрос выполнялся дольше {STATEMENT_TIMEOUT_MS // 1000} с и был остановлен"
                    raise AgentError(message, e.pgcode, d.constraint_name, d.column_name, d.message_detail) from e

    @staticmethod
    def _execute(conn, mode, sql, params, max_rows):
        result = QueryResult()
        if mode == "read":
            # курсор на стороне сервера: из большой таблицы забираются только нужные строки
            with conn.cursor(name="mhub_read") as cur:
                cur.itersize = 1000
                cur.execute(sql, params)
                rows = cur.fetchmany(max_rows + 1) if max_rows else cur.fetchall()
                result.columns = [c.name for c in cur.description]
        else:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                result.rowcount = cur.rowcount
                rows = cur.fetchall() if cur.description else []
                result.columns = [c.name for c in cur.description] if cur.description else []
        if max_rows and len(rows) > max_rows:
            rows, result.truncated = rows[:max_rows], True
        result.rows = rows
        if mode == "read":
            result.rowcount = len(rows)
        return result

    def _drop(self, mode):
        conn = self._conns.pop(mode, None)
        if conn is not None:
            try:
                conn.close()
            except psycopg2.Error:
                pass

    def snapshot(self):
        """Читает структуру своей БД под ролью чтения: information_schema и pg_constraint.

        Возвращает {схема: {таблица: {"columns": {...}, "constraints": {...}}}}.
        """
        skip = SYSTEM_SCHEMAS
        tables = self.run("read", """
            SELECT table_schema, table_name FROM information_schema.tables
            WHERE table_type = 'BASE TABLE' AND table_schema <> ALL(%s) ORDER BY 1, 2""", (list(skip),)).rows
        snap = {}
        for sc, tb in tables:
            snap.setdefault(sc, {})[tb] = {"columns": {}, "constraints": {}}
        cols = self.run("read", """
            SELECT table_schema, table_name, column_name, ordinal_position, data_type, udt_name,
                   character_maximum_length, numeric_precision, numeric_scale, is_nullable = 'YES',
                   column_default, is_identity = 'YES', is_generated = 'ALWAYS'
            FROM information_schema.columns WHERE table_schema <> ALL(%s)""", (list(skip),)).rows
        for sc, tb, name, *attrs in cols:
            if tb in snap.get(sc, {}):
                snap[sc][tb]["columns"][name] = dict(zip(COLUMN_ATTRS, attrs))
        cons = self.run("read", """
            SELECT n.nspname, c.relname, k.conname, k.contype::text, rn.nspname, rc.relname,
                   k.confupdtype::text, k.confdeltype::text, pg_get_constraintdef(k.oid),
                   (SELECT array_agg(a.attname::text ORDER BY u.o) FROM unnest(k.conkey) WITH ORDINALITY u(n, o)
                    JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.n),
                   (SELECT array_agg(a.attname::text ORDER BY u.o) FROM unnest(k.confkey) WITH ORDINALITY u(n, o)
                    JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.n)
            FROM pg_constraint k
            JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN pg_class rc ON rc.oid = k.confrelid LEFT JOIN pg_namespace rn ON rn.oid = rc.relnamespace
            WHERE k.contype IN ('p', 'u', 'f', 'c') AND n.nspname <> ALL(%s)""", (list(skip),)).rows
        for sc, tb, name, kind, rs, rt, up, de, definition, kc, rc in cons:
            if tb not in snap.get(sc, {}):
                continue
            fk = kind == "f"
            snap[sc][tb]["constraints"][name] = {
                "type": CONSTRAINT_KIND[kind],
                "ref_table": f"{rs}.{rt}" if fk else None,
                "update_rule": FK_RULE[up] if fk else None,
                "delete_rule": FK_RULE[de] if fk else None,
                "check_clause": definition if kind == "c" else None,
                "columns": list(kc or []),
                "ref_columns": list(rc or []) if fk else [],
            }
        return snap


COLUMN_ATTRS = ("ordinal_position", "data_type", "udt_name", "char_max_length", "numeric_precision",
                "numeric_scale", "is_nullable", "column_default", "is_identity", "is_generated")
CONSTRAINT_ATTRS = ("type", "ref_table", "columns", "ref_columns", "update_rule", "delete_rule", "check_clause")


class AgentRegistry:
    """Агенты по имени набора кредов. Исполнитель и каталог знают только код источника."""

    def __init__(self, sources=SOURCES):
        self._agents = {code: Agent(cfg) for code, cfg in sources.items()}

    def get(self, credential_ref):
        try:
            return self._agents[credential_ref]
        except KeyError:
            raise AgentError(f"нет агента для набора кредов «{credential_ref}»") from None

    def configs(self):
        return [a.cfg for a in self._agents.values()]
