"""Настройки подключений. Пароли берутся только из окружения (файл .env).

Адрес БД по умолчанию: имя сервиса docker compose и порт 5432.
Переменная MH_ADDR_<СЕРВИС>=host:port заменяет адрес, например для запуска вне Docker.
"""
import os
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
    service: str
    dbname: str

    def params(self):
        host, port = ENV.get("MH_ADDR_" + self.service.upper(), f"{self.service}:5432").rsplit(":", 1)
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
        return role, ENV[self.env_prefix + var]


SOURCES = {
    "airlines": SourceConfig("airlines", "Авиаперевозки", DbAddress("airlines", "demo"), 55431,
                             "airlines_ro", "airlines_rw", "AIRLINES"),
    "adventureworks": SourceConfig("adventureworks", "AdventureWorks", DbAddress("adventureworks", "adventureworks"), 55432,
                                   "adventureworks_ro", "adventureworks_rw", "ADVENTUREWORKS"),
    "tpch": SourceConfig("tpch", "TPC-H", DbAddress("tpch", "tpch"), 55433, "tpch_ro", "tpch_rw", "TPCH"),
}

META_DB = DbAddress("metadata", "metadata")
META_USER, META_PASSWORD_VAR = "meta_admin", "META_PASSWORD"
TEMPLATES_DB = DbAddress("templates", "templates")
TEMPLATES_USER, TEMPLATES_PASSWORD_VAR = "tpl_admin", "TEMPLATES_PASSWORD"

STATEMENT_TIMEOUT_MS = int(ENV.get("MH_STATEMENT_TIMEOUT_MS", "30000"))
PAGE_SIZE = 50
TEMPLATE_MAX_ROWS = 500
