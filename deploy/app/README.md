# Приложение каталога метаданных

Веб-интерфейс и серверная часть. Модули повторяют функциональную схему (`docs/functional-scheme.md`):

| Модуль | Часть схемы | Подключается к |
|---|---|---|
| `mhub/web.py`, `mhub/pages/` | Интерфейс: просмотр таблиц, форма INSERT, шаблоны, сверка и diff | ни к одной БД |
| `mhub/executor.py` | Исполнитель запросов | каталог и агенты |
| `mhub/templates_service.py` | Сервис шаблонов | БД шаблонов, логин `tpl_admin` |
| `mhub/catalog.py` | Каталог метаданных: загрузка, сверка, diff, применение | хранилище, логин `meta_admin` |
| `mhub/agent.py` | Агенты источников | только своя БД, роли `_ro` и `_rw` |

## Запуск на ПК

В папке `metadata-hub`, PowerShell, Docker Desktop запущен:

| Действие | Команда |
|---|---|
| Собрать и запустить | `docker compose up -d --build app` |
| Открыть | http://127.0.0.1:55480 |
| Проверить (данные источников не меняет) | `docker compose run --rm app python selftest.py` |
| Логи | `docker compose logs --tail 40 app` |
| Остановить только приложение | `docker compose stop app` |

Сервис `app` описан в `docker-compose.override.yml`, Docker Compose читает его вместе с `docker-compose.yml`. Пароли приложение берёт из `.env`.

## Без Docker

Нужен Python 3.12: `pip install -r requirements.txt`, затем `python -m mhub 55480`. Адреса БД задаются переменными `MH_ADDR_AIRLINES=127.0.0.1:55431`, `MH_ADDR_ADVENTUREWORKS=127.0.0.1:55432`, `MH_ADDR_TPCH=127.0.0.1:55433`, `MH_ADDR_METADATA=127.0.0.1:55434`, `MH_ADDR_TEMPLATES=127.0.0.1:55435`.
