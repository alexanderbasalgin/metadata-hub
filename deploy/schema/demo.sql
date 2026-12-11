-- Тестовая внешняя БД demo: пример составных ключей из задания.
-- A имеет составной первичный ключ (a, b), B и C ссылаются на него составными внешними ключами.
CREATE SCHEMA demo;

CREATE TABLE demo.a (a INTEGER, b INTEGER, name TEXT, PRIMARY KEY (a, b));
CREATE TABLE demo.b (a INTEGER NOT NULL, b INTEGER NOT NULL, FOREIGN KEY (a, b) REFERENCES demo.a (a, b));
CREATE TABLE demo.c (a INTEGER NOT NULL, b INTEGER NOT NULL, FOREIGN KEY (a, b) REFERENCES demo.a (a, b));

INSERT INTO demo.a VALUES (1, 1, 'первая'), (1, 2, 'вторая');
INSERT INTO demo.b VALUES (1, 1);
INSERT INTO demo.c VALUES (1, 2);
