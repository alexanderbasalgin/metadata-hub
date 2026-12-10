"""Настройки подключений. Пароли берутся только из окружения (файл .env).

Список внешних БД лежит в sources.json (рядом с docker-compose.yml), их число не ограничено.
Адрес БД по умолчанию: имя сервиса docker compose и порт 5432.
Переменная MH_ADDR_<КОД>=host:port заменяет адрес, например для запуска вне Docker.
"""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path


def _read_env_file():
    env = {}
    path = Path(os.environ.get("MH_ENV_FILE", Path(__file__).resolve().parents[2] / ".env"))
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
    return env


ENV = _read_env_file()
ENV.update(os.environ)


@dataclass(frozen=True)
class DbAddress:
    service: str          # имя сервиса docker compose или хост
    dbname: str
    port: int = 5432
    override: str = ""    # ключ переменной MH_ADDR_<КЛЮЧ>, по умолчанию имя сервиса

    def params(self):
        key = "MH_ADDR_" + (self.override or self.service).upper()
        host, port = ENV.get(key, f"{self.service}:{self.port}").rsplit(":", 1)
        return {"host": host, "port": int(port), "dbname": self.dbname}


@dataclass(frozen=True)
class SourceConfig:
    code: str            # код источника и имя набора кредов (meta.source.credential_ref)
    title: str
    address: DbAddress
    published_port: int  # порт на ПК, записывается в meta.source для справки
    read_role: str
    write_role: str
    env_prefix: str

    def credentials(self, mode):
        role, var = (self.read_role, "_RO_PASSWORD") if mode == "read" else (self.write_role, "_RW_PASSWORD")
        try:
            return role, ENV[self.env_prefix + var]
        except KeyError:
            raise KeyError(f"нет пароля {self.env_prefix + var} в .env для источника {self.code}") from None


def _sources_file():
    if ENV.get("MH_SOURCES_FILE"):
        return Path(ENV["MH_SOURCES_FILE"])
    here = Path(__file__).resolve()
    for path in (here.parents[2] / "sources.json", here.parents[1] / "sources.json"):
        if path.exists():
            return path
    raise FileNotFoundError("нет файла sources.json со списком внешних БД (или переменной MH_SOURCES_FILE)")


def load_sources(path=None):
    """Список внешних БД из sources.json. Их может быть сколько угодно: новый источник это запись в файле
    и пароли <PREFIX>_RO_PASSWORD, <PREFIX>_RW_PASSWORD в .env, код программы не меняется."""
    items = json.loads(Path(path or _sources_file()).read_text(encoding="utf-8"))["sources"]
    out = {}
    for s in items:
        code = s["code"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", code):
            raise ValueError(f"код источника «{code}»: латиница, цифры и _, до 32 символов")
        if code in out:
            raise ValueError(f"источник {code} указан в sources.json дважды")
        out[code] = SourceConfig(
            code, s.get("title", code),
            DbAddress(s.get("host", code), s.get("dbname", code), int(s.get("port", 5432)), override=code),
            int(s.get("published_port", s.get("port", 5432))),
            s.get("read_role", code + "_ro"), s.get("write_role", code + "_rw"),
            s.get("env_prefix", code.upper()))
    return out


SOURCES = load_sources()

META_DB = DbAddress("metadata", "metadata")
META_USER, META_PASSWORD_VAR = "meta_admin", "META_PASSWORD"
TEMPLATES_DB = DbAddress("templates", "templates")
TEMPLATES_USER, TEMPLATES_PASSWORD_VAR = "tpl_admin", "TEMPLATES_PASSWORD"

STATEMENT_TIMEOUT_MS = int(ENV.get("MH_STATEMENT_TIMEOUT_MS", "30000"))
PAGE_SIZE = 50
