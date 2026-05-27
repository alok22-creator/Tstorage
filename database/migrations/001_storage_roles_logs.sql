CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE users ADD COLUMN storage_limit_gb REAL NOT NULL DEFAULT 5;
ALTER TABLE users ADD COLUMN storage_used_bytes INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN storage_chat TEXT;
ALTER TABLE users ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user';

ALTER TABLE files ADD COLUMN folder_id INTEGER;
ALTER TABLE files ADD COLUMN telegram_chat_id TEXT;
ALTER TABLE files ADD COLUMN extension TEXT;
ALTER TABLE files ADD COLUMN original_filename TEXT;

CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    parent_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (parent_id) REFERENCES folders (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS upload_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    file_id INTEGER,
    action TEXT NOT NULL,
    filename TEXT,
    file_size INTEGER DEFAULT 0,
    ip_address TEXT,
    user_agent TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL,
    FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_files_user_uploaded ON files(user_id, uploaded_at DESC);
CREATE INDEX IF NOT EXISTS idx_files_user_filename ON files(user_id, filename);
CREATE INDEX IF NOT EXISTS idx_files_user_folder ON files(user_id, folder_id);
CREATE INDEX IF NOT EXISTS idx_logs_created ON upload_logs(created_at DESC);

UPDATE users
SET storage_limit_gb = ROUND(CAST(quota_bytes AS REAL) / 1073741824, 2)
WHERE quota_bytes IS NOT NULL;

UPDATE users SET role = 'admin' WHERE is_admin = 1;

UPDATE users
SET storage_used_bytes = (
    SELECT COALESCE(SUM(file_size), 0)
    FROM files
    WHERE files.user_id = users.id
);

UPDATE files SET original_filename = filename WHERE original_filename IS NULL;
UPDATE files SET extension = lower(substr(filename, instr(filename, '.') + 1))
WHERE extension IS NULL AND instr(filename, '.') > 0;

INSERT OR IGNORE INTO schema_migrations (version) VALUES ('001_storage_roles_logs');
