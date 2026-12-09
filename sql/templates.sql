-- База шаблонов: хранит только шаблоны UPDATE «обновить запись по ключу».
-- Источник и таблица хранятся по именам: это отдельная база, ссылок (FK) между базами не бывает,
-- а id в базе метаданных могут поменяться после пересинхронизации.

CREATE SCHEMA IF NOT EXISTS tpl;

-- Шаблон запроса
CREATE TABLE tpl.template (
    template_id   SERIAL       PRIMARY KEY,
    template_name VARCHAR(120) NOT NULL UNIQUE,
    source_name   VARCHAR(64)  NOT NULL,
    schema_name   VARCHAR(64)  NOT NULL,
    table_name    VARCHAR(64)  NOT NULL,
    sql_text      TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    used_count    INTEGER      NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    last_used_at  TIMESTAMPTZ,
    -- В базе шаблонов только UPDATE.
    CONSTRAINT template_update_only CHECK (upper(ltrim(sql_text)) LIKE 'UPDATE %')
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

-- Новые значения полей (NULL = записать NULL). У каждого шаблона хотя бы одно поле.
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
