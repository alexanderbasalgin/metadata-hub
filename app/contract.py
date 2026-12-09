from pydantic import BaseModel, Field


# Реквизиты входа в базу-источник.
class Access(BaseModel):
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    db_name: str = Field(min_length=1, max_length=63)
    db_user: str = Field(min_length=1, max_length=63)
    password: str


class Source(Access):
    name: str = Field(min_length=1, max_length=63)
    agent: str


# Таблица, ключ и значения для операций с записью.
class Target(BaseModel):
    schema_name: str
    table: str
    keys: dict[str, str] = Field(default_factory=dict)
    changes: dict[str, str | None] = Field(default_factory=dict)
    version: str = ""


# Агент дополнительно получает описание таблицы.
class AgentRequest(Target):
    access: Access
    definition: dict


# Сохранённая операция привязана к источнику по имени.
class Template(Target):
    name: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=1, max_length=63)
    operation: str = Field(pattern="^(SELECT|UPDATE)$")
