import json
import os
import re
from pathlib import Path

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row


# Общие настройки и обработка ошибок REST-сервисов.
def application(title):
    app = FastAPI(title=title)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.exception_handler(psycopg.Error)
    async def database_error(request, exc):
        if isinstance(exc, psycopg.OperationalError):
            msg = "Источник недоступен. Проверьте адрес, порт, имя базы, логин и пароль."
        elif isinstance(exc, psycopg.errors.InsufficientPrivilege):
            msg = "У учётной записи недостаточно прав для этой операции."
        elif isinstance(exc, psycopg.errors.UniqueViolation):
            msg = "Такое имя, адрес или уникальное значение уже занято."
        elif isinstance(exc, psycopg.DataError):
            msg = "Значение не соответствует типу поля."
        elif isinstance(exc, psycopg.IntegrityError):
            msg = "Изменение нарушает ограничение целостности."
        else:
            msg = "База отклонила операцию."
        state = exc.sqlstate or "connection"
        return JSONResponse({"detail": f"{msg} ({state})"}, status_code=409)

    return app


def secret(name):
    folder = os.getenv("SECRET_DIR") or ("/cipher" if name == "cipher" else "/dbsecret")
    return (Path(folder) / name).read_text().strip()


# Соединение с одной из двух служебных баз.
def db(kind):
    return psycopg.connect(
        host=os.environ[f"{kind}_HOST"],
        port=os.getenv(f"{kind}_PORT", "5432"),
        dbname=os.getenv(f"{kind}_NAME", kind.lower() + "_db"),
        user=os.getenv("STORE_USER", "app"),
        password=secret("db_password"),
        connect_timeout=5,
        row_factory=dict_row,
        options="-c search_path=" + ("meta_v2" if kind == "META" else "tpl"),
    )


# Вызов другого сервиса внутри сети проекта.
def remote(url, method="GET", **kwargs):
    try:
        response = httpx.request(
            method, url, trust_env=False, timeout=httpx.Timeout(180, connect=8), **kwargs
        )
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Сервис недоступен или истекло время ожидания.") from exc
    if response.is_error:
        try:
            detail = response.json()["detail"]
        except (ValueError, KeyError):
            detail = "Внутренний сервис отклонил запрос."
        raise HTTPException(response.status_code, detail)
    return response.json()


# Список баз-источников задан в sources.json: одна запись на базу, код не меняется.
def sources_file():
    if os.getenv("SOURCES_FILE"):
        return Path(os.environ["SOURCES_FILE"])
    return Path(__file__).resolve().parents[1] / "sources.json"


def load_sources(path=None):
    items = json.loads(Path(path or sources_file()).read_text(encoding="utf-8"))["sources"]
    result = {}
    for item in items:
        code = item["code"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", code) or code in result:
            raise ValueError("Неверный или повторный код источника в sources.json: " + code)
        # Агент базы: из sources.json, из переменной <КОД>_AGENT или по имени контейнера.
        item["agent_url"] = os.getenv(
            code.upper() + "_AGENT", item.get("agent_url") or f"http://agent-{code}:8000"
        )
        item.setdefault("title", code)
        result[code] = item
    return result
