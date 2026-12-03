-- LEGO: каталог Rebrickable (наборы, детали, цвета, минифигурки, составы наборов).
-- Данные: CSV с https://rebrickable.com/downloads/, ключи и ограничения объявлены здесь.
-- Порядок таблиц совпадает с порядком загрузки: сначала родители.
CREATE SCHEMA lego;

CREATE TABLE lego.themes (
    id        INTEGER     PRIMARY KEY,
    name      VARCHAR(64) NOT NULL,
    parent_id INTEGER     REFERENCES lego.themes ON DELETE RESTRICT
);

CREATE TABLE lego.colors (
    id        INTEGER     PRIMARY KEY,
    name      VARCHAR(64) NOT NULL UNIQUE,
    rgb       CHAR(6)     NOT NULL CHECK (rgb ~ '^[0-9A-Fa-f]{6}$'),
    is_trans  BOOLEAN     NOT NULL DEFAULT FALSE,
    num_parts INTEGER     NOT NULL DEFAULT 0 CHECK (num_parts >= 0),
    num_sets  INTEGER     NOT NULL DEFAULT 0 CHECK (num_sets >= 0),
    y1        SMALLINT,
    y2        SMALLINT,
    CHECK (y1 <= y2)
);

CREATE TABLE lego.part_categories (
    id   INTEGER      PRIMARY KEY,
    name VARCHAR(128) NOT NULL UNIQUE
);

CREATE TABLE lego.parts (
    part_num      VARCHAR(32)  PRIMARY KEY,
    name          VARCHAR(256) NOT NULL,
    part_cat_id   INTEGER      NOT NULL REFERENCES lego.part_categories ON DELETE RESTRICT,
    part_material VARCHAR(32)  NOT NULL DEFAULT 'Plastic'
        CHECK (part_material IN ('Plastic', 'Flexible Plastic', 'Rubber', 'Metal', 'Cloth', 'Foam', 'Cardboard/Paper'))
);

-- Связи деталей: печать, сборка, пара, вариант и т. п. Ключ из трёх колонок, две из них ссылаются на одну таблицу.
CREATE TABLE lego.part_relationships (
    rel_type        CHAR(1)     NOT NULL CHECK (rel_type IN ('A', 'B', 'M', 'P', 'R', 'T')),
    child_part_num  VARCHAR(32) NOT NULL REFERENCES lego.parts ON DELETE CASCADE,
    parent_part_num VARCHAR(32) NOT NULL REFERENCES lego.parts ON DELETE CASCADE,
    PRIMARY KEY (rel_type, child_part_num, parent_part_num)
);

-- Конкретный элемент: деталь в цвете с заводским номером.
CREATE TABLE lego.elements (
    element_id VARCHAR(16) PRIMARY KEY,
    part_num   VARCHAR(32) NOT NULL REFERENCES lego.parts ON DELETE CASCADE,
    color_id   INTEGER     NOT NULL REFERENCES lego.colors ON DELETE RESTRICT,
    design_id  VARCHAR(16)
);

CREATE TABLE lego.sets (
    set_num   VARCHAR(32)  PRIMARY KEY,
    name      VARCHAR(256) NOT NULL,
    year      SMALLINT     NOT NULL CHECK (year BETWEEN 1940 AND 2100),
    theme_id  INTEGER      NOT NULL REFERENCES lego.themes ON DELETE RESTRICT,
    num_parts INTEGER      NOT NULL DEFAULT 0 CHECK (num_parts >= 0),
    img_url   VARCHAR(256)
);

CREATE TABLE lego.minifigs (
    fig_num   VARCHAR(32)  PRIMARY KEY,
    name      VARCHAR(256) NOT NULL,
    num_parts INTEGER      NOT NULL DEFAULT 0 CHECK (num_parts >= 0),
    img_url   VARCHAR(256)
);

-- Опись (версия состава) набора или минифигурки. set_num указывает то на sets, то на minifigs, поэтому FK нет.
CREATE TABLE lego.inventories (
    id      INTEGER     PRIMARY KEY,
    version SMALLINT    NOT NULL DEFAULT 1 CHECK (version >= 1),
    set_num VARCHAR(32) NOT NULL,
    UNIQUE (set_num, version)
);

-- Детали описи. Одна деталь одного цвета может быть и основной, и запасной, поэтому is_spare входит в ключ.
CREATE TABLE lego.inventory_parts (
    inventory_id INTEGER      NOT NULL REFERENCES lego.inventories ON DELETE CASCADE,
    part_num     VARCHAR(32)  NOT NULL REFERENCES lego.parts ON DELETE RESTRICT,
    color_id     INTEGER      NOT NULL REFERENCES lego.colors ON DELETE RESTRICT,
    quantity     INTEGER      NOT NULL CHECK (quantity > 0),
    is_spare     BOOLEAN      NOT NULL DEFAULT FALSE,
    img_url      VARCHAR(256),
    PRIMARY KEY (inventory_id, part_num, color_id, is_spare)
);

CREATE TABLE lego.inventory_sets (
    inventory_id INTEGER     NOT NULL REFERENCES lego.inventories ON DELETE CASCADE,
    set_num      VARCHAR(32) NOT NULL REFERENCES lego.sets ON DELETE RESTRICT,
    quantity     INTEGER     NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (inventory_id, set_num)
);

CREATE TABLE lego.inventory_minifigs (
    inventory_id INTEGER     NOT NULL REFERENCES lego.inventories ON DELETE CASCADE,
    fig_num      VARCHAR(32) NOT NULL REFERENCES lego.minifigs ON DELETE RESTRICT,
    quantity     INTEGER     NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (inventory_id, fig_num)
);
