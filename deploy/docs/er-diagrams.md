# ER-диаграммы проекта

В проекте пять баз данных. Две спроектированы нами, три внешние взяты готовыми. Этот файл описывает, где лежит каждая диаграмма, что на ней изображено и как её читать.

| База | Схема | Таблиц | Связей (FK) | Где диаграмма |
|---|---|---|---|---|
| Хранилище метаданных | `meta` | 8 | 10 | `docs/diagrams/er-meta.png`, раздел в `docs/stage1.html` |
| БД шаблонов | `tpl` | 3 | 2 | `docs/diagrams/er-templates.png`, раздел в `docs/stage1.html` |
| Авиаперевозки | `bookings` | 9 | 8 | DBeaver, порт 55431 |
| TPC-H | `tpch` | 8 | 10 | DBeaver, порт 55433 |
| AdventureWorks | 5 схем | 68 | 90 | DBeaver, порт 55432 |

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
| `template` | Шаблон: имя, вид (SELECT или INSERT), цель и текст запроса |
| `template_param` | Параметры запроса: имя, колонка, тип, обязательность, сохранённое значение |
| `template_run` | Запуск: выполненный SQL, значения, время, статус, число строк, ошибка |

Как читать связи:

- **`template` → `template_param`:** две черты и вилка. Параметры принадлежат шаблону и удаляются вместе с ним.
- **`template` → `template_run`:** кольцо с чертой и вилка. `template_id` может быть NULL: при удалении шаблона история запусков остаётся.
- **Пунктир к хранилищу метаданных:** это другая БД, поэтому внешнего ключа быть не может. Цель шаблона задана именами `source_code`, `schema_name`, `table_name` и должна проверяться по хранилищу перед запуском.

## Авиаперевозки

**Где:** DBeaver, порт 55431, база `demo`, схема `bookings`.

Демобаза Postgres Pro, всего записей: 10 702 083.

| Таблица | Что хранит | Строк | PK | FK |
|---|---|---|---|---|
| `bookings` | Бронирования | 1 292 893 | `book_ref` | нет |
| `tickets` | Билеты и пассажиры | 2 973 937 | `ticket_no` | `book_ref` → `bookings` |
| `segments` | Перелёт по билету: билет, рейс, класс, цена | 3 941 249 | `ticket_no`, `flight_id` | `flight_id` → `flights`<br>`ticket_no` → `tickets` |
| `boarding_passes` | Посадочные талоны | 2 463 832 | `ticket_no`, `flight_id` | `ticket_no + flight_id` → `segments` |
| `flights` | Рейсы и их статусы | 21 758 | `flight_id` | нет |
| `routes` | Маршруты с периодом действия | 1 162 | нет | `airplane_code` → `airplanes_data`<br>`arrival_airport` → `airports_data`<br>`departure_airport` → `airports_data` |
| `airports_data` | Аэропорты | 5 501 | `airport_code` | нет |
| `airplanes_data` | Модели самолётов | 10 | `airplane_code` | нет |
| `seats` | Места в салоне по моделям | 1 741 | `airplane_code`, `seat_no` | `airplane_code` → `airplanes_data` |

На диаграмме видны **две группы таблиц, не связанные между собой**. Это не ошибка отображения.

- **Продажи:** `bookings` → `tickets` → `segments` → `flights`, к `segments` присоединяется `boarding_passes`.
- **Справочники:** `routes` ссылается на `airports_data` и `airplanes_data`, `seats` ссылается на `airplanes_data`.

Группы разделены потому, что у `flights.route_no` нет внешнего ключа: у `routes` нет первичного ключа. Один номер маршрута может встречаться несколько раз с разными периодами действия, а пересечение периодов запрещает ограничение EXCLUDE. Наше хранилище такое ограничение не сохраняет.

Что здесь важно для проекта:

- `boarding_passes → segments` это составной FK по двум колонкам.
- У `segments` и `boarding_passes` колонки первичного ключа одновременно входят во внешние ключи.
- От `routes` к `airports_data` идут две линии: аэропорт вылета и аэропорт прилёта.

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

## AdventureWorks

**Где:** DBeaver, порт 55432, база `adventureworks`. Открывайте каждую схему отдельно, на одной картинке 68 таблиц не читаются.

Учебная база производственной компании, всего записей: 759 239.

| Схема | Таблиц | Строк | FK | Из них в другие схемы |
|---|---|---|---|---|
| `person` | 13 | 141 250 | 14 | 1 |
| `humanresources` | 6 | 934 | 6 | 1 |
| `production` | 25 | 349 894 | 28 | 1 |
| `purchasing` | 5 | 13 426 | 9 | 5 |
| `sales` | 19 | 253 735 | 33 | 12 |

Короткие схемы `pe`, `hr`, `pr`, `pu`, `sa` содержат только представления, таблиц и связей в них нет.

Что важно для проекта:

- **Единственный составной FK:** `sales.salesorderdetail` → `sales.specialofferproduct`.
- **Связи между схемами:** на диаграмме одной схемы DBeaver может их не показать, поэтому они перечислены в таблицах ниже с именем схемы.
- **Несколько FK на одну таблицу:** `production.billofmaterials` дважды ссылается на `product`, `sales.currencyrate` дважды на `currency`, `sales.salesorderheader` дважды на `person.address`.
- **Таблица без связей:** `production.transactionhistoryarchive` не имеет FK, на диаграмме она стоит отдельно. Таблицы-справочники тоже не имеют своих FK, но на них ссылаются другие.

### Схема `person`

Люди, организации, адреса и контакты. Основа схемы: `businessentity`, общий предок для людей, поставщиков и магазинов.

| Таблица | Строк | PK | FK |
|---|---|---|---|
| `address` | 19 614 | `addressid` | `stateprovinceid` → `stateprovince` |
| `addresstype` | 6 | `addresstypeid` | нет |
| `businessentity` | 20 777 | `businessentityid` | нет |
| `businessentityaddress` | 19 614 | `businessentityid`, `addressid`, `addresstypeid` | `addressid` → `address`<br>`addresstypeid` → `addresstype`<br>`businessentityid` → `businessentity` |
| `businessentitycontact` | 909 | `businessentityid`, `personid`, `contacttypeid` | `businessentityid` → `businessentity`<br>`contacttypeid` → `contacttype`<br>`personid` → `person` |
| `contacttype` | 20 | `contacttypeid` | нет |
| `countryregion` | 238 | `countryregioncode` | нет |
| `emailaddress` | 19 972 | `businessentityid`, `emailaddressid` | `businessentityid` → `person` |
| `password` | 19 972 | `businessentityid` | `businessentityid` → `person` |
| `person` | 19 972 | `businessentityid` | `businessentityid` → `businessentity` |
| `personphone` | 19 972 | `businessentityid`, `phonenumber`, `phonenumbertypeid` | `businessentityid` → `person`<br>`phonenumbertypeid` → `phonenumbertype` |
| `phonenumbertype` | 3 | `phonenumbertypeid` | нет |
| `stateprovince` | 181 | `stateprovinceid` | `countryregioncode` → `countryregion`<br>`territoryid` → `sales.salesterritory` |

### Схема `humanresources`

Сотрудники, отделы, смены, история работы и зарплаты. `employee` опирается на `person.person`.

| Таблица | Строк | PK | FK |
|---|---|---|---|
| `department` | 16 | `departmentid` | нет |
| `employee` | 290 | `businessentityid` | `businessentityid` → `person.person` |
| `employeedepartmenthistory` | 296 | `businessentityid`, `startdate`, `departmentid`, `shiftid` | `departmentid` → `department`<br>`businessentityid` → `employee`<br>`shiftid` → `shift` |
| `employeepayhistory` | 316 | `businessentityid`, `ratechangedate` | `businessentityid` → `employee` |
| `jobcandidate` | 13 | `jobcandidateid` | `businessentityid` → `employee` |
| `shift` | 3 | `shiftid` | нет |

### Схема `production`

Товары и категории, модели, спецификации, склады, производственные заказы и складские операции.

| Таблица | Строк | PK | FK |
|---|---|---|---|
| `billofmaterials` | 2 679 | `billofmaterialsid` | `productassemblyid` → `product`<br>`componentid` → `product`<br>`unitmeasurecode` → `unitmeasure` |
| `culture` | 8 | `cultureid` | нет |
| `document` | 12 | `documentnode` | `owner` → `humanresources.employee` |
| `illustration` | 5 | `illustrationid` | нет |
| `location` | 14 | `locationid` | нет |
| `product` | 504 | `productid` | `productmodelid` → `productmodel`<br>`productsubcategoryid` → `productsubcategory`<br>`sizeunitmeasurecode` → `unitmeasure`<br>`weightunitmeasurecode` → `unitmeasure` |
| `productcategory` | 4 | `productcategoryid` | нет |
| `productcosthistory` | 395 | `productid`, `startdate` | `productid` → `product` |
| `productdescription` | 762 | `productdescriptionid` | нет |
| `productdocument` | 32 | `productid`, `documentnode` | `documentnode` → `document`<br>`productid` → `product` |
| `productinventory` | 1 069 | `productid`, `locationid` | `locationid` → `location`<br>`productid` → `product` |
| `productlistpricehistory` | 395 | `productid`, `startdate` | `productid` → `product` |
| `productmodel` | 128 | `productmodelid` | нет |
| `productmodelillustration` | 7 | `productmodelid`, `illustrationid` | `illustrationid` → `illustration`<br>`productmodelid` → `productmodel` |
| `productmodelproductdescriptionculture` | 762 | `productmodelid`, `productdescriptionid`, `cultureid` | `cultureid` → `culture`<br>`productdescriptionid` → `productdescription`<br>`productmodelid` → `productmodel` |
| `productphoto` | 101 | `productphotoid` | нет |
| `productproductphoto` | 504 | `productid`, `productphotoid` | `productid` → `product`<br>`productphotoid` → `productphoto` |
| `productreview` | 4 | `productreviewid` | `productid` → `product` |
| `productsubcategory` | 37 | `productsubcategoryid` | `productcategoryid` → `productcategory` |
| `scrapreason` | 16 | `scrapreasonid` | нет |
| `transactionhistory` | 113 443 | `transactionid` | `productid` → `product` |
| `transactionhistoryarchive` | 89 253 | `transactionid` | нет |
| `unitmeasure` | 38 | `unitmeasurecode` | нет |
| `workorder` | 72 591 | `workorderid` | `productid` → `product`<br>`scrapreasonid` → `scrapreason` |
| `workorderrouting` | 67 131 | `workorderid`, `productid`, `operationsequence` | `locationid` → `location`<br>`workorderid` → `workorder` |

### Схема `purchasing`

Поставщики и закупки.

| Таблица | Строк | PK | FK |
|---|---|---|---|
| `productvendor` | 460 | `productid`, `businessentityid` | `productid` → `production.product`<br>`unitmeasurecode` → `production.unitmeasure`<br>`businessentityid` → `vendor` |
| `purchaseorderdetail` | 8 845 | `purchaseorderid`, `purchaseorderdetailid` | `productid` → `production.product`<br>`purchaseorderid` → `purchaseorderheader` |
| `purchaseorderheader` | 4 012 | `purchaseorderid` | `employeeid` → `humanresources.employee`<br>`shipmethodid` → `shipmethod`<br>`vendorid` → `vendor` |
| `shipmethod` | 5 | `shipmethodid` | нет |
| `vendor` | 104 | `businessentityid` | `businessentityid` → `person.businessentity` |

### Схема `sales`

Клиенты, заказы, продавцы, скидки, валюты и территории.

| Таблица | Строк | PK | FK |
|---|---|---|---|
| `countryregioncurrency` | 109 | `countryregioncode`, `currencycode` | `countryregioncode` → `person.countryregion`<br>`currencycode` → `currency` |
| `creditcard` | 19 118 | `creditcardid` | нет |
| `currency` | 105 | `currencycode` | нет |
| `currencyrate` | 13 532 | `currencyrateid` | `fromcurrencycode` → `currency`<br>`tocurrencycode` → `currency` |
| `customer` | 19 820 | `customerid` | `personid` → `person.person`<br>`territoryid` → `salesterritory`<br>`storeid` → `store` |
| `personcreditcard` | 19 118 | `businessentityid`, `creditcardid` | `creditcardid` → `creditcard`<br>`businessentityid` → `person.person` |
| `salesorderdetail` | 121 317 | `salesorderid`, `salesorderdetailid` | `salesorderid` → `salesorderheader`<br>`specialofferid + productid` → `specialofferproduct` |
| `salesorderheader` | 31 465 | `salesorderid` | `billtoaddressid` → `person.address`<br>`shiptoaddressid` → `person.address`<br>`creditcardid` → `creditcard`<br>`currencyrateid` → `currencyrate`<br>`customerid` → `customer`<br>`salespersonid` → `salesperson`<br>`territoryid` → `salesterritory`<br>`shipmethodid` → `purchasing.shipmethod` |
| `salesorderheadersalesreason` | 27 647 | `salesorderid`, `salesreasonid` | `salesorderid` → `salesorderheader`<br>`salesreasonid` → `salesreason` |
| `salesperson` | 17 | `businessentityid` | `businessentityid` → `humanresources.employee`<br>`territoryid` → `salesterritory` |
| `salespersonquotahistory` | 163 | `businessentityid`, `quotadate` | `businessentityid` → `salesperson` |
| `salesreason` | 10 | `salesreasonid` | нет |
| `salestaxrate` | 29 | `salestaxrateid` | `stateprovinceid` → `person.stateprovince` |
| `salesterritory` | 10 | `territoryid` | `countryregioncode` → `person.countryregion` |
| `salesterritoryhistory` | 17 | `businessentityid`, `startdate`, `territoryid` | `businessentityid` → `salesperson`<br>`territoryid` → `salesterritory` |
| `shoppingcartitem` | 3 | `shoppingcartitemid` | `productid` → `production.product` |
| `specialoffer` | 16 | `specialofferid` | нет |
| `specialofferproduct` | 538 | `specialofferid`, `productid` | `productid` → `production.product`<br>`specialofferid` → `specialoffer` |
| `store` | 701 | `businessentityid` | `businessentityid` → `person.businessentity`<br>`salespersonid` → `salesperson` |
