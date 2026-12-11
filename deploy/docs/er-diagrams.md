# ER-диаграммы проекта

В проекте пять баз данных. Две спроектированы нами, три внешние взяты готовыми. Этот файл описывает, где лежит каждая диаграмма, что на ней изображено и как её читать.

| База | Схема | Таблиц | Связей (FK) | Где диаграмма |
|---|---|---|---|---|
| Хранилище метаданных | `meta` | 8 | 10 | `docs/diagrams/er-meta.png`, раздел в `docs/stage1.html` |
| БД шаблонов | `tpl` | 3 | 2 | `docs/diagrams/er-templates.png`, раздел в `docs/stage1.html` |
| LEGO | `lego` | 12 | 14 | DBeaver, порт 55431 |
| Формула-1 | `f1` | 18 | 29 | DBeaver, порт 55432 |
| TPC-H | `tpch` | 8 | 10 | DBeaver, порт 55433 |

Для двух своих баз рядом с PNG лежат `.svg` и редактируемый `.drawio`. Для внешних БД готовых файлов нет: диаграмма строится в DBeaver из живой базы. Подключение описано в `README.md`. Путь к диаграмме: подключение, Базы данных, база, Схемы, двойной щелчок по схеме, вкладка «Диаграмма».

## Как читать диаграммы

**Наши диаграммы.** Прямоугольник с заголовком это таблица. Строка внутри это колонка, справа её тип.

| Обозначение | Смысл |
|---|---|
| `PK` | Колонка входит в первичный ключ |
| `FK` | Колонка ссылается на другую таблицу |
| `UQ` | Колонка входит в ограничение UNIQUE |
| Серый текст | Колонка допускает NULL |
| Две черты на конце линии | Ровно одна запись |
| Кольцо с чертой | Ноль или одна запись |
| Вилка | Много записей |
| Пунктирная линия | Логическая связь без внешнего ключа |

Пример: линия от `meta.source` к `meta.db_schema` с двумя чертами и вилкой значит, что у одного источника много схем, а каждая схема принадлежит ровно одному источнику.

**Диаграммы DBeaver.** Жирные колонки сверху таблицы это первичный ключ. Линия это внешний ключ. Точка на конце линии стоит на стороне «много», то есть у таблицы, где лежит FK. Составной FK рисуется одной линией, поэтому пары колонок смотрите в таблицах ниже.

## Хранилище метаданных

**Где:** `docs/diagrams/er-meta.png`. **Для чего:** хранит структуру всех внешних БД и историю сверок.

На диаграмме три части.

**Верхний ряд, слева направо: структура внешней БД.** Каждая таблица соответствует уровню вложенности.

| Таблица | Что хранит | Откуда берётся |
|---|---|---|
| `source` | Внешняя БД: адрес и имя набора кредов. Паролей здесь нет | Заполняется при подключении источника |
| `db_schema` | Схемы внешней БД | `information_schema.schemata` |
| `db_table` | Таблицы | `information_schema.tables` |
| `db_column` | Колонки: тип, длина, NULL, значение по умолчанию, identity | `information_schema.columns` |

**Справа внизу: ключи и ограничения.**

| Таблица | Что хранит | Откуда берётся |
|---|---|---|
| `db_constraint` | Одно ограничение таблицы: PK, UNIQUE, FK или CHECK | `pg_constraint` |
| `constraint_column` | Одна колонка внутри ограничения | `pg_constraint` |

`constraint_column` выделена цветом: она и решает задачу составных ключей. Её первичный ключ состоит из ограничения и позиции, поэтому:

- `position` хранит порядок колонок в составном ключе;
- `ref_column_id` хранит пару «колонка и колонка родителя»;
- одна колонка может входить в несколько ограничений.

От `db_table` к `db_constraint` идут две линии. `table_id` значит «ограничение принадлежит этой таблице». `ref_table_id` значит «этот FK ссылается на эту таблицу», поэтому она заполнена только у FK. Так же от `db_column` к `constraint_column` идут две линии: сама колонка ключа и колонка родителя.

Пример из TPC-H. У таблицы `lineitem` есть два разных FK, и `l_partkey` входит в оба:

| Ограничение | Цель | Позиция | Колонка | Колонка родителя |
|---|---|---|---|---|
| `lineitem_l_partkey_l_suppkey_fkey` | `partsupp` | 1 | `l_partkey` | `ps_partkey` |
| `lineitem_l_partkey_l_suppkey_fkey` | `partsupp` | 2 | `l_suppkey` | `ps_suppkey` |
| `lineitem_l_partkey_fkey` | `part` | 1 | `l_partkey` | `p_partkey` |

**Слева внизу: история.**

| Таблица | Что хранит |
|---|---|
| `sync_run` | Запуск загрузки или сверки: вид, время, статус |
| `diff_item` | Одно найденное отличие: объект, вид изменения, значение у нас и в источнике |

`diff_item` пока пуста: программы сверки ещё нет.

## БД шаблонов

**Где:** `docs/diagrams/er-templates.png`. **Для чего:** хранит ранее набранные запросы и историю их запусков.

| Таблица | Что хранит |
|---|---|
| `template` | Шаблон: имя, цель и текст запроса INSERT (CHECK не пускает другие команды) |
| `template_param` | Параметры запроса: имя, колонка, тип, обязательность, сохранённое значение |
| `template_run` | Запуск: выполненный SQL, значения, время, статус, число строк, ошибка |

Как читать связи:

- **`template` → `template_param`:** две черты и вилка. Параметры принадлежат шаблону и удаляются вместе с ним.
- **`template` → `template_run`:** кольцо с чертой и вилка. `template_id` может быть NULL: при удалении шаблона история запусков остаётся.
- **Пунктир к хранилищу метаданных:** это другая БД, поэтому внешнего ключа быть не может. Цель шаблона задана именами `source_code`, `schema_name`, `table_name` и должна проверяться по хранилищу перед запуском.

## LEGO

**Где:** DBeaver, порт 55431, база `lego`, схема `lego`.

Каталог Rebrickable: наборы LEGO, детали, цвета, минифигурки и составы наборов, всего записей: 1 920 406. Данные выгружены 03.12.2026, ключи и ограничения объявлены в нашем DDL (`schema/lego.sql`).

| Таблица | Что хранит | Строк | PK | FK |
|---|---|---|---|---|
| `themes` | Тематики наборов, вложенные друг в друга | 499 | `id` | `parent_id` → `themes` |
| `colors` | Цвета | 275 | `id` | нет |
| `part_categories` | Категории деталей | 76 | `id` | нет |
| `parts` | Детали | 65 054 | `part_num` | `part_cat_id` → `part_categories` |
| `part_relationships` | Связи деталей: печать, пара, вариант, сборка | 37 639 | `rel_type`, `child_part_num`, `parent_part_num` | `child_part_num` → `parts`<br>`parent_part_num` → `parts` |
| `elements` | Деталь в конкретном цвете с заводским номером | 114 841 | `element_id` | `part_num` → `parts`<br>`color_id` → `colors` |
| `sets` | Наборы | 28 857 | `set_num` | `theme_id` → `themes` |
| `minifigs` | Минифигурки | 17 405 | `fig_num` | нет |
| `inventories` | Описи наборов и минифигурок по версиям | 48 255 | `id` | нет |
| `inventory_parts` | Детали в описи | 1 576 189 | `inventory_id`, `part_num`, `color_id`, `is_spare` | `inventory_id` → `inventories`<br>`part_num` → `parts`<br>`color_id` → `colors` |
| `inventory_sets` | Наборы внутри набора | 5 227 | `inventory_id`, `set_num` | `inventory_id` → `inventories`<br>`set_num` → `sets` |
| `inventory_minifigs` | Минифигурки в наборе | 26 089 | `inventory_id`, `fig_num` | `inventory_id` → `inventories`<br>`fig_num` → `minifigs` |

Диаграмма читается от описи: к `inventories` сходятся три таблицы `inventory_*`, а они ссылаются на справочники `parts`, `colors`, `sets`, `minifigs`. Самое важное:

- Четыре составных первичных ключа. У `inventory_parts` ключ из четырёх колонок, и три из них одновременно внешние ключи. Одна деталь одного цвета бывает в описи и основной, и запасной, поэтому `is_spare` тоже входит в ключ.
- `part_relationships` дважды ссылается на `parts`, а `themes` ссылается сама на себя.
- У `inventories.set_num` внешнего ключа нет: колонка указывает то на набор, то на минифигурку. На диаграмме линии от `inventories` к `sets` нет, такую связь БД не проверяет.
- Составной UNIQUE `(set_num, version)` у `inventories` и CHECK по двум колонкам `y1 <= y2` у `colors`.

## Формула-1

**Где:** DBeaver, порт 55432, база `f1`, схема `f1`.

Чемпионаты Формулы-1 с 1950 года по данным Jolpica-F1 (преемник Ergast), всего записей: 903 085. Дамп от 17.11.2026. Структура повторяет базу Jolpica: первичный ключ везде суррогатный `id` (identity), а естественные ключи объявлены составными UNIQUE.

| Таблица | Что хранит | Строк | Естественный ключ (UNIQUE) | FK |
|---|---|---|---|---|
| `season` | Сезоны | 77 | `year` | `championship_system_id` → `championship_system` |
| `championship_system` | Правила подсчёта зачёта | 11 | `reference` | нет |
| `point_system` | Правила начисления очков | 24 | `reference` | нет |
| `circuit` | Трассы | 78 | `reference` | нет |
| `driver` | Пилоты | 885 | `reference` | нет |
| `base_team` | Команда без учёта переименований | 0 | `name` | нет |
| `team` | Команды | 214 | `reference` | `base_team_id` → `base_team` |
| `team_driver` | Пилот в команде на сезон | 3 634 | `team_id`, `driver_id`, `season_id` | `team_id` → `team`<br>`driver_id` → `driver`<br>`season_id` → `season` |
| `round` | Этапы (Гран-при) | 1 173 | `season_id`, `number` | `season_id` → `season`<br>`circuit_id` → `circuit` |
| `round_entry` | Участие пилота команды в этапе | 27 768 | `round_id`, `team_driver_id`, `car_number` | `round_id` → `round`<br>`team_driver_id` → `team_driver` |
| `session` | Сессии этапа: тренировки, квалификации, гонка | 5 130 | `round_id`, `number` | `round_id` → `round`<br>`point_system_id` → `point_system` |
| `session_entry` | Результат участника в сессии | 52 256 | `session_id`, `round_entry_id` | `session_id` → `session`<br>`round_entry_id` → `round_entry` |
| `lap` | Круги | 746 897 | `session_entry_id`, `number` | `session_entry_id` → `session_entry` |
| `pit_stop` | Пит-стопы | 13 203 | `session_entry_id`, `number`; `lap_id` | `session_entry_id` → `session_entry`<br>`lap_id` → `lap` |
| `penalty` | Штрафы | 0 | нет | `earned_id` → `session_entry`<br>`served_id` → `session_entry` |
| `championship_adjustment` | Дисквалификации и снятые очки | 3 | нет | `season_id` → `season`<br>`driver_id` → `driver`<br>`team_id` → `team` |
| `driver_championship` | Личный зачёт после каждой сессии с очками | 37 065 | нет | `session_id` → `session`<br>`driver_id` → `driver`<br>`season_id` → `season`<br>`round_id` → `round` |
| `team_championship` | Командный зачёт после каждой сессии с очками | 14 667 | нет | `session_id` → `session`<br>`team_id` → `team`<br>`season_id` → `season`<br>`round_id` → `round` |

У всех таблиц, кроме этих колонок, есть уникальный `api_id`, внешний идентификатор API.

Диаграмма читается двумя ветками, которые сходятся в `session_entry`:

- **Когда:** `season` → `round` → `session` → `session_entry` → `lap` → `pit_stop`.
- **Кто:** `team`, `driver` и `season` → `team_driver` → `round_entry` → `session_entry`.

Самое важное:

- Семь составных UNIQUE. Это естественные ключи предметной области, например «номер круга внутри участия в сессии».
- Правила удаления разные. Почти везде CASCADE. SET NULL у `penalty`, `team.base_team_id` и `season.championship_system_id`. RESTRICT у `session.point_system_id`. Сверка замечает смену правила ON DELETE.
- `penalty` дважды ссылается на `session_entry`: где штраф получен и где отбыт.
- `pit_stop.lap_id` одновременно FK и UNIQUE, это связь один к одному с кругом.
- У беззнаковых полей Django стоит CHECK `>= 0`, таких ограничений 35. Ещё один CHECK ограничивает список типов сессии.
- Два частичных уникальных индекса (`... WHERE`) не являются ограничениями и в хранилище не попадают.
- `base_team` и `penalty` в дампе пустые: структура есть, данных нет.

## TPC-H

**Где:** DBeaver, порт 55433, база `tpch`, схема `tpch`.

Учебная база заказов и поставок, всего записей: 432 844. Данные сгенерированы, ключи объявлены в нашем DDL.

| Таблица | Что хранит | Строк | PK | FK |
|---|---|---|---|---|
| `region` | Регионы мира | 5 | `r_regionkey` | нет |
| `nation` | Страны | 25 | `n_nationkey` | `n_regionkey` → `region` |
| `customer` | Покупатели | 7 500 | `c_custkey` | `c_nationkey` → `nation` |
| `orders` | Заказы | 75 000 | `o_orderkey` | `o_custkey` → `customer` |
| `lineitem` | Строки заказов | 299 814 | `l_orderkey`, `l_linenumber` | `l_orderkey` → `orders`<br>`l_partkey` → `part`<br>`l_partkey + l_suppkey` → `partsupp`<br>`l_suppkey` → `supplier` |
| `supplier` | Поставщики | 500 | `s_suppkey` | `s_nationkey` → `nation` |
| `part` | Детали | 10 000 | `p_partkey` | нет |
| `partsupp` | Какой поставщик поставляет какую деталь | 40 000 | `ps_partkey`, `ps_suppkey` | `ps_partkey` → `part`<br>`ps_suppkey` → `supplier` |

Диаграмма читается от справочников к заказам: `region` → `nation` → `customer` → `orders` → `lineitem`. Вторая ветка идёт через поставки: `nation` → `supplier` и `part` сходятся в `partsupp`.

Главная таблица здесь `lineitem`, от неё идут четыре линии. Самое важное:

- `l_partkey` и `l_suppkey` входят сразу в два FK: в одиночный и в составной на `partsupp`.
- Именно этот случай не умеет хранить таблица `meta.catalog` из готовой реализации, а наша схема хранит.
- На диаграмме DBeaver составной FK выглядит как обычная линия к `partsupp`.
