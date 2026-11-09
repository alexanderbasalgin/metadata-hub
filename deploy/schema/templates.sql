-- БД шаблонов: ранее набранные запросы, которые можно выполнить из интерфейса.
-- Это отдельная БД, поэтому внешних ключей на хранилище метаданных нет:
-- цель шаблона задаётся именами и проверяется по хранилищу перед запуском.
CREATE SCHEMA IF NOT EXISTS tpl;

CREATE TABLE tpl.template (
    template_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    template_name VARCHAR(120) NOT NULL UNIQUE,
    template_kind VARCHAR(6)   NOT NULL CHECK (template_kind IN ('SELECT', 'INSERT')),
    source_code   VARCHAR(32)  NOT NULL,
    schema_name   VARCHAR(63)  NOT NULL,
    table_name    VARCHAR(63)  NOT NULL,
    sql_text      TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CHECK (upper(ltrim(sql_text)) LIKE template_kind || '%')
);

-- Параметр запроса: значение, набранное в форме, или условие фильтра
CREATE TABLE tpl.template_param (
    template_id BIGINT      NOT NULL REFERENCES tpl.template ON DELETE CASCADE,
    position    INTEGER     NOT NULL CHECK (position > 0),
    param_name  VARCHAR(63) NOT NULL,
    column_name VARCHAR(63) NOT NULL,
    data_type   VARCHAR(63) NOT NULL,
    is_required BOOLEAN     NOT NULL DEFAULT FALSE,
    saved_value TEXT,
    PRIMARY KEY (template_id, position),
    UNIQUE (template_id, param_name)
);

-- История запусков; остаётся и после удаления шаблона
CREATE TABLE tpl.template_run (
    run_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    template_id   BIGINT REFERENCES tpl.template ON DELETE SET NULL,
    executed_sql  TEXT        NOT NULL,
    param_values  JSONB       NOT NULL DEFAULT '{}',
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    status        VARCHAR(7)  NOT NULL DEFAULT 'RUNNING'
        CHECK (status IN ('RUNNING', 'OK', 'FAILED')),
    rows_affected BIGINT,
    error_text    TEXT
);

CREATE INDEX idx_tpl_target ON tpl.template (source_code, schema_name, table_name);
CREATE INDEX idx_run_tpl    ON tpl.template_run (template_id, started_at DESC);
