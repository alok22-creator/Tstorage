ALTER TABLE users ADD COLUMN storage_chat TEXT;
ALTER TABLE files ADD COLUMN telegram_chat_id TEXT;

INSERT OR IGNORE INTO schema_migrations (version) VALUES ('002_per_user_telegram_storage');
