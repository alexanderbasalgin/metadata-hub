-- База шаблонов: ранее набранные запросы «найти запись по ключу» (SELECT) и «обновить по ключу» (UPDATE).
-- Источник и таблица хранятся по именам: это отдельная база, ссылок (FK) между базами не бывает,
-- а id в базе метаданных могут поменяться после пересинхронизации.

CREATE SCHEMA IF NOT EXISTS tpl;

-- Шаблон запроса
CREATE TABLE tpl.template (
    template_id   SERIAL       PRIMARY KEY,
    template_name VARCHAR(120) NOT NULL UNIQUE,
    template_type VARCHAR(6)   NOT NULL CHECK (template_type IN ('SELECT', 'UPDATE')),
    source_name   VARCHAR(64)  NOT NULL,
    schema_name   VARCHAR(64)  NOT NULL,
    table_name    VARCHAR(64)  NOT NULL,
    sql_text      TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    used_count    INTEGER      NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    last_used_at  TIMESTAMPTZ
);

-- Значения ключа, по которому ищется запись. Составной ключ = несколько строк.
CREATE TABLE tpl.template_key_value (
    template_id      INTEGER     NOT NULL REFERENCES tpl.template ON DELETE CASCADE,
    ordinal_position SMALLINT    NOT NULL CHECK (ordinal_position > 0),
    column_name      VARCHAR(64) NOT NULL,
    key_value        TEXT        NOT NULL,
    PRIMARY KEY (template_id, ordinal_position),
    UNIQUE (template_id, column_name)
);

-- Новые значения полей для UPDATE (NULL = записать NULL)
CREATE TABLE tpl.template_set_value (
    template_id INTEGER     NOT NULL REFERENCES tpl.template ON DELETE CASCADE,
    column_name VARCHAR(64) NOT NULL,
    new_value   TEXT,
    PRIMARY KEY (template_id, column_name)
);

-- UUID защищает от двойного учёта запуска.
CREATE TABLE tpl.execution (
    execution_id uuid PRIMARY KEY,
    template_id integer NOT NULL REFERENCES tpl.template ON DELETE CASCADE
);
