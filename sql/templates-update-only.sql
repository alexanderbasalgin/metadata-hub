-- Перевод уже созданной базы шаблонов на шаблоны только UPDATE.
-- Запуск в PowerShell из папки проекта:
--   Get-Content sql/templates-update-only.sql | docker compose exec -T template-db psql -U app -d templates_db -v ON_ERROR_STOP=1
-- Удаляет сохранённые шаблоны поиска (SELECT) вместе с их ключами и учётом запусков.
BEGIN;
DELETE FROM tpl.template WHERE template_type <> 'UPDATE';
ALTER TABLE tpl.template DROP COLUMN template_type;
ALTER TABLE tpl.template ADD CONSTRAINT template_update_only CHECK (upper(ltrim(sql_text)) LIKE 'UPDATE %');
COMMIT;
