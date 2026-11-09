-- Хранилище метаданных: нормализованная копия структуры внешних БД.
-- Источник данных: information_schema внешней БД; ключи уточняются по pg_constraint.
CREATE SCHEMA IF NOT EXISTS meta;

-- Внешняя БД. Паролей здесь нет: только имя набора кредов в секретах.
CREATE TABLE meta.source (
    source_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_code    VARCHAR(32)  NOT NULL UNIQUE,
    title          VARCHAR(120) NOT NULL,
    host           VARCHAR(255) NOT NULL,
    port           INTEGER      NOT NULL CHECK (port BETWEEN 1 AND 65535),
    db_name        VARCHAR(63)  NOT NULL,
    credential_ref VARCHAR(64)  NOT NULL,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE
);

-- information_schema.schemata
CREATE TABLE meta.db_schema (
    schema_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id   BIGINT      NOT NULL REFERENCES meta.source ON DELETE CASCADE,
    schema_name VARCHAR(63) NOT NULL,
    UNIQUE (source_id, schema_name)
);

-- information_schema.tables
CREATE TABLE meta.db_table (
    table_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    schema_id  BIGINT      NOT NULL REFERENCES meta.db_schema ON DELETE CASCADE,
    table_name VARCHAR(63) NOT NULL,
    table_type VARCHAR(16) NOT NULL DEFAULT 'BASE TABLE',
    UNIQUE (schema_id, table_name)
);

-- information_schema.columns: всё, что нужно для формы INSERT и для сверки
CREATE TABLE meta.db_column (
    column_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_id          BIGINT      NOT NULL REFERENCES meta.db_table ON DELETE CASCADE,
    column_name       VARCHAR(63) NOT NULL,
    ordinal_position  INTEGER     NOT NULL,
    data_type         VARCHAR(63) NOT NULL,
    udt_name          VARCHAR(63) NOT NULL,
    char_max_length   INTEGER,
    numeric_precision INTEGER,
    numeric_scale     INTEGER,
    is_nullable       BOOLEAN     NOT NULL,
    column_default    TEXT,
    is_identity       BOOLEAN     NOT NULL DEFAULT FALSE,
    is_generated      BOOLEAN     NOT NULL DEFAULT FALSE,
    UNIQUE (table_id, column_name),
    UNIQUE (table_id, ordinal_position)
);

-- information_schema.table_constraints + referential_constraints + check_constraints
CREATE TABLE meta.db_constraint (
    constraint_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_id        BIGINT      NOT NULL REFERENCES meta.db_table ON DELETE CASCADE,
    constraint_name VARCHAR(63) NOT NULL,
    constraint_type VARCHAR(11) NOT NULL
        CHECK (constraint_type IN ('PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY', 'CHECK')),
    ref_table_id    BIGINT REFERENCES meta.db_table ON DELETE CASCADE,
    update_rule     VARCHAR(11),
    delete_rule     VARCHAR(11),
    check_clause    TEXT,
    UNIQUE (table_id, constraint_name),
    CHECK ((constraint_type = 'FOREIGN KEY') = (ref_table_id IS NOT NULL)),
    CHECK ((constraint_type = 'CHECK') = (check_clause IS NOT NULL))
);

-- information_schema.key_column_usage: строка на колонку ключа.
-- Ключ строки содержит ограничение, поэтому колонка может входить в несколько FK,
-- а составной ключ хранит и порядок, и пары «колонка -> колонка родителя».
CREATE TABLE meta.constraint_column (
    constraint_id BIGINT  NOT NULL REFERENCES meta.db_constraint ON DELETE CASCADE,
    position      INTEGER NOT NULL CHECK (position > 0),
    column_id     BIGINT  NOT NULL REFERENCES meta.db_column ON DELETE CASCADE,
    ref_column_id BIGINT  REFERENCES meta.db_column ON DELETE CASCADE,
    PRIMARY KEY (constraint_id, position),
    UNIQUE (constraint_id, column_id)
);

-- Запуск загрузки или сверки
CREATE TABLE meta.sync_run (
    run_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id   BIGINT      NOT NULL REFERENCES meta.source ON DELETE CASCADE,
    run_kind    VARCHAR(8)  NOT NULL CHECK (run_kind IN ('LOAD', 'CHECK')),
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    status      VARCHAR(8)  NOT NULL DEFAULT 'RUNNING'
        CHECK (status IN ('RUNNING', 'SAME', 'DIFF', 'APPLIED', 'FAILED')),
    error_text  TEXT
);

-- Одно отличие между хранилищем и внешней БД
CREATE TABLE meta.diff_item (
    diff_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       BIGINT       NOT NULL REFERENCES meta.sync_run ON DELETE CASCADE,
    object_kind  VARCHAR(10)  NOT NULL
        CHECK (object_kind IN ('SCHEMA', 'TABLE', 'COLUMN', 'CONSTRAINT')),
    object_path  VARCHAR(255) NOT NULL,
    change_kind  VARCHAR(7)   NOT NULL CHECK (change_kind IN ('ADDED', 'REMOVED', 'CHANGED')),
    attribute    VARCHAR(63),
    stored_value TEXT,
    live_value   TEXT
);

CREATE INDEX idx_column_table     ON meta.db_column (table_id);
CREATE INDEX idx_constraint_ref   ON meta.db_constraint (ref_table_id);
CREATE INDEX idx_constraint_col   ON meta.constraint_column (column_id);
CREATE INDEX idx_run_source       ON meta.sync_run (source_id, started_at DESC);
CREATE INDEX idx_diff_run         ON meta.diff_item (run_id);
