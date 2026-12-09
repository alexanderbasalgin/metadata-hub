-- Проект хранилища метаданных для PostgreSQL 16.
-- Для отдельной meta_db. Запуск один раз в новой схеме meta_v2.
-- Существующая версия каталога и три БД-источника здесь не изменяются.
BEGIN;
CREATE SCHEMA meta_v2;
SET LOCAL search_path TO meta_v2;

CREATE TABLE source (
    source_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_name text NOT NULL UNIQUE,
    host text NOT NULL,
    port integer NOT NULL CHECK (port BETWEEN 1 AND 65535),
    db_name text NOT NULL,
    api_url text NOT NULL,
    current_snapshot_id bigint,
    UNIQUE (host, port, db_name)
);

CREATE TABLE source_credential (
    source_id bigint PRIMARY KEY REFERENCES source,
    db_user text NOT NULL,
    db_password_enc bytea NOT NULL, -- зашифрованный пароль; ключ хранится в конфигурации сервиса
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Одно наблюдение структуры в конкретный момент.
CREATE TABLE schema_snapshot (
    snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES source,
    captured_at timestamptz NOT NULL,
    accepted_at timestamptz,
    scope jsonb NOT NULL, -- отсортированный перечень схем и версия правил сбора
    UNIQUE (source_id, snapshot_id)
);
ALTER TABLE source ADD FOREIGN KEY (source_id, current_snapshot_id)
    REFERENCES schema_snapshot (source_id, snapshot_id);

CREATE TABLE db_schema (
    schema_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL REFERENCES schema_snapshot,
    schema_name text NOT NULL,
    UNIQUE (snapshot_id, schema_name),
    UNIQUE (snapshot_id, schema_id)
);
CREATE TABLE db_table (
    table_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL,
    schema_id bigint NOT NULL,
    table_name text NOT NULL,
    table_type text NOT NULL CHECK (table_type IN ('BASE TABLE', 'VIEW')),
    FOREIGN KEY (snapshot_id, schema_id) REFERENCES db_schema (snapshot_id, schema_id),
    UNIQUE (schema_id, table_name),
    UNIQUE (snapshot_id, table_id)
);
CREATE TABLE db_column (
    column_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_id bigint NOT NULL REFERENCES db_table,
    column_name text NOT NULL,
    ordinal_position integer NOT NULL CHECK (ordinal_position > 0),
    data_type text NOT NULL, -- полный тип с длиной / точностью
    is_nullable boolean NOT NULL,
    writable boolean NOT NULL,
    UNIQUE (table_id, column_name),
    UNIQUE (table_id, ordinal_position),
    UNIQUE (table_id, column_id)
);
-- Заголовок ключа; его колонки перечислены отдельно.
CREATE TABLE db_constraint (
    constraint_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL,
    table_id bigint NOT NULL,
    constraint_name text NOT NULL,
    constraint_type text NOT NULL CHECK (constraint_type IN ('PRIMARY KEY','UNIQUE','FOREIGN KEY')),
    properties jsonb NOT NULL DEFAULT '{}',
    ref_constraint_id bigint,
    key_origin text NOT NULL DEFAULT 'constraint' CHECK (key_origin IN ('constraint','unique_index')),
    FOREIGN KEY (snapshot_id, table_id) REFERENCES db_table (snapshot_id, table_id),
    UNIQUE (snapshot_id, constraint_id),
    UNIQUE (constraint_id, table_id),
    UNIQUE (constraint_id, constraint_type),
    UNIQUE (constraint_id, ref_constraint_id),
    UNIQUE (table_id, constraint_name, key_origin),
    FOREIGN KEY (snapshot_id, ref_constraint_id)
        REFERENCES db_constraint (snapshot_id, constraint_id) DEFERRABLE INITIALLY DEFERRED,
    CHECK ((constraint_type = 'FOREIGN KEY') = (ref_constraint_id IS NOT NULL)),
    CHECK (key_origin <> 'unique_index' OR constraint_type = 'UNIQUE')
);
CREATE UNIQUE INDEX one_pk_per_table ON db_constraint(table_id) WHERE constraint_type = 'PRIMARY KEY';

-- Одна строка на позицию ключа и соответствующую колонку FK.
CREATE TABLE constraint_column (
    constraint_id bigint NOT NULL,
    ordinal_position integer NOT NULL CHECK (ordinal_position > 0),
    column_id bigint NOT NULL,
    table_id bigint NOT NULL,
    ref_constraint_id bigint,
    ref_column_id bigint,
    constraint_type text NOT NULL,
    FOREIGN KEY (constraint_id, constraint_type) REFERENCES db_constraint (constraint_id, constraint_type),
    CHECK ((constraint_type = 'FOREIGN KEY') = (ref_column_id IS NOT NULL)),
    PRIMARY KEY (constraint_id, ordinal_position),
    UNIQUE (constraint_id, column_id),
    UNIQUE (constraint_id, ref_column_id),
    FOREIGN KEY (constraint_id, table_id) REFERENCES db_constraint (constraint_id, table_id),
    FOREIGN KEY (table_id, column_id) REFERENCES db_column (table_id, column_id),
    FOREIGN KEY (constraint_id, ref_constraint_id)
        REFERENCES db_constraint (constraint_id, ref_constraint_id),
    FOREIGN KEY (ref_constraint_id, ref_column_id)
        REFERENCES constraint_column (constraint_id, column_id) DEFERRABLE INITIALLY DEFERRED,
    CHECK ((ref_column_id IS NULL) = (ref_constraint_id IS NULL))
);
-- До фиксации снимка загрузчик проверяет целиком:
-- позиции каждого ключа 1..N; у FK все N строк указывают на колонки
-- одного целевого PK/UNIQUE; число и набор целевых колонок совпадают.
-- Для обычного PK/UNIQUE ссылочные поля во всех строках равны NULL.

-- Один запуск сравнения, включая неудачные проверки.
CREATE TABLE diff_run (
    run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES source,
    base_snapshot_id bigint,
    observed_snapshot_id bigint,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running','initial','equal','different','error')),
    error_code text,
    FOREIGN KEY (source_id, base_snapshot_id) REFERENCES schema_snapshot (source_id, snapshot_id),
    FOREIGN KEY (source_id, observed_snapshot_id) REFERENCES schema_snapshot (source_id, snapshot_id),
    CHECK ((status = 'running') = (finished_at IS NULL)),
    CHECK ((status = 'error') = (error_code IS NOT NULL)),
    CHECK ((status IN ('initial','equal','different')) = (observed_snapshot_id IS NOT NULL)),
    CHECK (status <> 'initial' OR base_snapshot_id IS NULL),
    CHECK (status NOT IN ('equal','different') OR base_snapshot_id IS NOT NULL)
);
-- Одна строка на отличие между двумя снимками.
CREATE TABLE diff_change (
    change_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id bigint NOT NULL REFERENCES diff_run,
    object_kind text NOT NULL CHECK (object_kind IN ('schema','table','column','key')),
    object_path text[] NOT NULL, -- отдельные компоненты имени, без разбиения по точкам
    operation text NOT NULL CHECK (operation IN ('added','removed','changed')),
    old_value jsonb,
    new_value jsonb,
    UNIQUE (run_id, object_kind, object_path),
    CHECK ((operation IN ('removed','changed')) = (old_value IS NOT NULL)),
    CHECK ((operation IN ('added','changed')) = (new_value IS NOT NULL)),
    CHECK (old_value IS DISTINCT FROM new_value)
);
CREATE INDEX snapshot_history ON schema_snapshot (source_id, captured_at);
CREATE INDEX run_history ON diff_run (source_id, started_at);
COMMIT;
