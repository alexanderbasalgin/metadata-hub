-- Переход уже созданной БД шаблонов на хранение только INSERT.
-- Новой БД не нужен: templates.sql сразу создаёт такую схему.
-- Шаблоны SELECT удаляются вместе с параметрами, их история запусков остаётся (template_id станет NULL).
-- Запуск в PowerShell: Get-Content schema/templates-insert-only.sql | docker compose exec -T templates psql -U tpl_admin -d templates -v ON_ERROR_STOP=1
BEGIN;
DELETE FROM tpl.template WHERE template_kind <> 'INSERT';
ALTER TABLE tpl.template DROP COLUMN template_kind;   -- вместе с ним уходит старый CHECK на вид шаблона
ALTER TABLE tpl.template ADD CONSTRAINT template_insert_only CHECK (upper(ltrim(sql_text)) LIKE 'INSERT%');
COMMIT;
