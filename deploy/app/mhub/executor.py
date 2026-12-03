"""Исполнитель запросов.

Структуру таблиц берёт только у каталога, проверяет значения и собирает SELECT и INSERT.
Имена берутся из хранилища и экранируются, значения всегда уходят параметрами.
Запрос выполняет агент нужного источника: SELECT под ролью чтения, INSERT под ролью записи.
"""
import datetime as dt
import json
import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .agent import AgentError
from .catalog import CatalogError
from .config import PAGE_SIZE, TEMPLATE_MAX_ROWS

OPERATORS = ("=", "<>", "<", "<=", ">", ">=", "LIKE", "IS NULL", "IS NOT NULL")
NO_VALUE_OPERATORS = ("IS NULL", "IS NOT NULL")
INT_RANGES = {"int2": 2 ** 15, "int4": 2 ** 31, "int8": 2 ** 63}
UNSORTABLE = {"json", "xml", "point", "line", "lseg", "box", "path", "polygon", "circle"}
TRUE_WORDS, FALSE_WORDS = {"true", "t", "1", "yes", "y", "да", "on"}, {"false", "f", "0", "no", "n", "нет", "off"}


class ExecError(Exception):
    """Ошибка для пользователя. field: колонка, к которой относится ошибка; fields: ошибки по полям формы."""

    def __init__(self, message, field=None, fields=None, pgcode=None):
        super().__init__(message)
        self.message, self.field, self.fields, self.pgcode = message, field, fields or {}, pgcode


@dataclass
class Param:
    name: str           # имя параметра в шаблоне: «колонка» или «колонка оператор»
    column: str
    data_type: str
    text: str | None    # значение как его ввёл пользователь
    value: object = None


@dataclass
class BuiltQuery:
    kind: str           # SELECT или INSERT
    source_code: str
    schema: str
    table: str
    sql: str
    params: list = field(default_factory=list)

    @property
    def values(self):
        return [p.value for p in self.params]

    def as_text(self):
        """SQL с подставленными значениями: только для показа, не для выполнения."""
        out = self.sql
        for p in self.params:
            out = out.replace("%s", "NULL" if p.text is None else "'" + p.text.replace("'", "''") + "'", 1)
        return out


def ident(name):
    return '"' + name.replace('"', '""') + '"'


def coerce(col, text):
    """Приводит введённую строку к типу колонки. Ошибку возвращает текстом для поля формы."""
    t, s = col.udt_name, text.strip()
    if t in INT_RANGES:
        if not re.fullmatch(r"[+-]?\d+", s):
            raise ValueError("нужно целое число")
        v = int(s)
        if not -INT_RANGES[t] <= v < INT_RANGES[t]:
            raise ValueError(f"число вне диапазона типа {col.data_type}")
        return v
    if t == "numeric":
        try:
            v = Decimal(s.replace(",", "."))
        except InvalidOperation:
            raise ValueError("нужно число, например 12.50") from None
        if not v.is_finite():
            raise ValueError("нужно конечное число")
        if col.numeric_precision:
            scale = col.numeric_scale or 0
            v = v.quantize(Decimal(1).scaleb(-scale)) if scale else v.to_integral_value()
            int_digits = len(str(abs(int(v)))) if abs(v) >= 1 else 0
            if int_digits > col.numeric_precision - scale:
                raise ValueError(f"не больше {col.numeric_precision - scale} цифр до запятой")
        return v
    if t in ("float4", "float8"):
        try:
            return float(s.replace(",", "."))
        except ValueError:
            raise ValueError("нужно число") from None
    if t == "bool":
        if s.lower() in TRUE_WORDS:
            return True
        if s.lower() in FALSE_WORDS:
            return False
        raise ValueError("нужно да или нет")
    try:
        if t == "date":
            return dt.date.fromisoformat(s)
        if t in ("timestamp", "timestamptz"):
            return dt.datetime.fromisoformat(s.replace("T", " "))
        if t in ("time", "timetz"):
            return dt.time.fromisoformat(s)
    except ValueError:
        raise ValueError({"date": "дата в виде 2026-12-02", "time": "время в виде 14:30:00",
                          "timetz": "время в виде 14:30:00+03:00"}.get(t, "дата и время в виде 2026-12-02 14:30:00")) from None
    if t == "uuid":
        try:
            return str(uuid.UUID(s))
        except ValueError:
            raise ValueError("нужен UUID, например 123e4567-e89b-12d3-a456-426614174000") from None
    if t in ("json", "jsonb"):
        try:
            json.loads(text)
        except ValueError as e:
            raise ValueError(f"неверный JSON: {e}") from None
        return text
    if t in ("varchar", "bpchar") and col.char_max_length and len(text) > col.char_max_length:
        raise ValueError(f"не больше {col.char_max_length} символов, введено {len(text)}")
    # text, interval, массивы, перечисления и прочее: PostgreSQL сам приведёт строку к типу
    return text


def input_kind(col):
    t = col.udt_name
    if t in INT_RANGES or t in ("numeric", "float4", "float8"):
        return "number"
    if t == "bool":
        return "bool"
    if t == "date":
        return "date"
    if t in ("timestamp", "timestamptz"):
        return "datetime"
    if t in ("json", "jsonb", "text", "xml") or (col.char_max_length or 0) > 200:
        return "textarea"
    return "text"


def check_single_statement(sql_text, kind):
    """Шаблон должен быть одной командой нужного вида."""
    body = sql_text.strip().rstrip(";").strip()
    if not re.match(rf"(?is)^{kind}\b", body):
        raise ExecError(f"шаблон типа {kind} должен начинаться с {kind}")
    i, quote = 0, None
    while i < len(body):
        ch = body[i]
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif body.startswith("--", i):
            nl = body.find("\n", i)
            i = len(body) if nl < 0 else nl
            continue
        elif ch == ";":
            raise ExecError("шаблон должен содержать одну команду")
        i += 1
    return body


class Executor:
    def __init__(self, catalog, agents):
        self.catalog = catalog
        self.agents = agents

    # ---------- схема только из каталога

    def describe(self, source, schema, table):
        try:
            return self.catalog.describe(source, schema, table)
        except CatalogError as e:
            raise ExecError(str(e)) from e

    def form(self, source, schema, table):
        """Описание полей формы INSERT, только по данным хранилища."""
        info = self.describe(source, schema, table)
        fields = []
        for c in info.columns:
            fks = [k for k in info.by_type("FOREIGN KEY") if c.name in k.columns]
            fields.append(dict(
                column=c, name=c.name, type=c.type_label, kind=input_kind(c), required=c.required,
                default=c.column_default, identity=c.is_identity, generated=c.is_generated,
                marks=info.marks(c.name), fks=[k.describe() for k in fks],
                # что предложить по умолчанию: БД подставит значение сама
                default_mode="default" if (c.column_default is not None or c.is_identity) else "value"))
        return info, fields

    # ---------- SELECT

    def build_select(self, source, schema, table, filters=(), sort=None, descending=False, page=None):
        info = self.describe(source, schema, table)
        where, params, errors = [], [], {}
        for i, (col_name, op, text) in enumerate(filters):
            col = info.column(col_name)
            if col is None:
                raise ExecError(f"колонки {col_name} нет в таблице {info.path}")
            if op not in OPERATORS:
                raise ExecError(f"неизвестный оператор {op}")
            if op in NO_VALUE_OPERATORS:
                where.append(f"{ident(col.name)} {op}")
                continue
            if op == "LIKE":
                where.append(f"{ident(col.name)}::text LIKE %s")
                params.append(Param(f"{col.name} LIKE", col.name, "text", text, text))
                continue
            try:
                value = coerce(col, text)
            except ValueError as e:
                errors[f"f{i}"] = f"{col.name}: {e}"
                continue
            where.append(f"{ident(col.name)} {op} %s")
            params.append(Param(f"{col.name} {op}", col.name, col.type_label, text, value))
        if errors:
            raise ExecError("неверное значение фильтра", fields=errors)
        if sort:
            if info.column(sort) is None:
                raise ExecError(f"колонки {sort} нет в таблице {info.path}")
            order = [sort]
        else:
            # по ключу, чтобы страницы не перемешивались; без PK по сортируемым колонкам
            order = info.primary_key or [c.name for c in info.columns if c.udt_name not in UNSORTABLE][:3]
        sql = f"SELECT {', '.join(ident(c.name) for c in info.columns)}\nFROM {ident(schema)}.{ident(table)}"
        if where:
            sql += "\nWHERE " + "\n  AND ".join(where)
        if order:
            sql += "\nORDER BY " + ", ".join(ident(c) + (" DESC" if descending else "") for c in order)
        if page is not None:
            sql += f"\nLIMIT {PAGE_SIZE + 1} OFFSET {(max(page, 1) - 1) * PAGE_SIZE}"
        return info, BuiltQuery("SELECT", source, schema, table, sql, _unique_names(params))

    def select(self, source, schema, table, filters=(), sort=None, descending=False, page=1):
        info, q = self.build_select(source, schema, table, filters, sort, descending, page)
        result = self._run(info, "read", q.sql, q.values, max_rows=PAGE_SIZE)
        return info, q, result

    # ---------- INSERT

    def build_insert(self, source, schema, table, values):
        """values: {колонка: (режим, текст)}, режим value, null или default."""
        info = self.describe(source, schema, table)
        unknown = set(values) - {c.name for c in info.columns}
        if unknown:
            raise ExecError(f"колонок {', '.join(sorted(unknown))} нет в таблице {info.path}")
        cols, params, errors = [], [], {}
        for c in info.columns:
            mode, text = values.get(c.name, ("default", None))
            if c.is_generated:
                if mode != "default":
                    errors[c.name] = "вычисляемая колонка, её заполняет БД"
                continue
            if mode == "default":
                if c.required:
                    errors[c.name] = "обязательное поле"
                continue
            if mode == "null":
                if not c.is_nullable:
                    errors[c.name] = "колонка NOT NULL, пустое значение недопустимо"
                    continue
                cols.append(c.name)
                params.append(Param(c.name, c.name, c.type_label, None, None))
                continue
            if text is None or text == "":
                # пустое необязательное поле: значение выберет БД (DEFAULT или NULL)
                if c.required:
                    errors[c.name] = "обязательное поле"
                continue
            try:
                value = coerce(c, text)
            except ValueError as e:
                errors[c.name] = str(e)
                continue
            cols.append(c.name)
            params.append(Param(c.name, c.name, c.type_label, text, value))
        if errors:
            raise ExecError("проверьте поля формы", fields=errors)
        target = f"{ident(schema)}.{ident(table)}"
        if cols:
            sql = (f"INSERT INTO {target} ({', '.join(ident(c) for c in cols)})\n"
                   f"VALUES ({', '.join(['%s'] * len(cols))})\nRETURNING *")
        else:
            sql = f"INSERT INTO {target} DEFAULT VALUES\nRETURNING *"
        return info, BuiltQuery("INSERT", source, schema, table, sql, params)

    def insert(self, source, schema, table, values, dry_run=False):
        info, q = self.build_insert(source, schema, table, values)
        result = self._run(info, "write", q.sql, q.values, commit=not dry_run, inserted=dict(zip(
            [p.column for p in q.params], [p.text for p in q.params])))
        return info, q, result

    # ---------- шаблоны

    def run_template(self, kind, source, schema, table, sql_text, params):
        """params: список (колонка, текст или None) в порядке мест %s."""
        info = self.describe(source, schema, table)
        body = check_single_statement(sql_text, kind)
        placeholders = len(re.findall(r"%s", body))
        if placeholders != len(params):
            raise ExecError(f"в SQL {placeholders} мест для параметров, а параметров {len(params)}")
        values, errors = [], {}
        for i, (col_name, text) in enumerate(params, 1):
            col = info.column(col_name)
            if col is None:
                errors[str(i)] = f"колонки {col_name} нет в таблице {info.path}, выполните сверку или исправьте шаблон"
                continue
            if text is None:
                values.append(None)
                continue
            try:
                values.append(text if kind == "SELECT" and "LIKE" in _param_context(body, i) else coerce(col, text))
            except ValueError as e:
                errors[str(i)] = f"{col_name}: {e}"
        if errors:
            raise ExecError("неверные параметры шаблона", fields=errors)
        if kind == "SELECT":
            return info, self._run(info, "read", body, values, max_rows=TEMPLATE_MAX_ROWS)
        return info, self._run(info, "write", body, values)

    # ---------- выполнение через агента

    def _run(self, info, mode, sql, values, max_rows=None, commit=True, inserted=None):
        try:
            return self.agents.get(info.credential_ref).run(mode, sql, values, max_rows=max_rows, commit=commit)
        except AgentError as e:
            raise self._explain(info, e, inserted or {}) from e

    @staticmethod
    def _explain(info, e, inserted):
        k = info.constraint(e.constraint) if e.constraint else None
        detail = f" ({e.detail})" if e.detail else ""
        if e.pgcode == "23505" and k:
            cols = ", ".join(k.columns)
            return ExecError(f"строка с таким значением ключа ({cols}) уже есть, ограничение {k.name}{detail}",
                             field=k.columns[0], pgcode=e.pgcode)
        if e.pgcode == "23503" and k and k.type == "FOREIGN KEY":
            vals = ", ".join(str(inserted.get(c, "?")) for c in k.columns)
            return ExecError(f"нет строки в {k.ref_table} с ({', '.join(k.ref_columns)}) = ({vals}). "
                             f"Нарушен внешний ключ {k.name}: ({', '.join(k.columns)}) → {k.ref_table}",
                             field=k.columns[0], pgcode=e.pgcode)
        if e.pgcode == "23514":
            clause = k.check_clause if k else ""
            return ExecError(f"нарушено ограничение {e.constraint}: {clause}".rstrip(": "), pgcode=e.pgcode)
        if e.pgcode == "23502":
            return ExecError(f"колонка {e.column} не может быть пустой", field=e.column, pgcode=e.pgcode)
        if e.pgcode in ("42703", "42P01"):
            return ExecError(f"структура источника отличается от каталога ({e.message}), выполните сверку", pgcode=e.pgcode)
        if e.pgcode == "42501":
            return ExecError(f"у роли агента нет прав на это действие: {e.message}", pgcode=e.pgcode)
        if e.pgcode == "25006":
            return ExecError("запрос пытается изменить данные, а выполняется в режиме только для чтения", pgcode=e.pgcode)
        return ExecError(e.message + detail + (f" [SQLSTATE {e.pgcode}]" if e.pgcode else ""), field=e.column, pgcode=e.pgcode)


def _unique_names(params):
    seen = {}
    for p in params:
        if p.name in seen:
            seen[p.name] += 1
            p.name = f"{p.name} #{seen[p.name]}"
        else:
            seen[p.name] = 1
    return params


def _param_context(sql, n):
    """Текст перед n-м %s: по нему видно, что параметр стоит после LIKE."""
    parts = sql.split("%s")
    return parts[n - 1][-30:].upper() if n - 1 < len(parts) else ""
