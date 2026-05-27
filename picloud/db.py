import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    quota_bytes INTEGER NOT NULL,
    storage_limit_gb REAL NOT NULL DEFAULT 5,
    storage_used_bytes INTEGER NOT NULL DEFAULT 0,
    storage_chat TEXT,
    is_banned INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    parent_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (parent_id) REFERENCES folders (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    folder_id INTEGER,
    filename TEXT NOT NULL,
    telegram_message_id INTEGER NOT NULL,
    telegram_chat_id TEXT,
    file_size INTEGER NOT NULL,
    mime_type TEXT,
    extension TEXT,
    original_filename TEXT,
    uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (folder_id) REFERENCES folders (id) ON DELETE SET NULL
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
"""


def connect_db(path=None):
    db_path = path or current_app.config["DATABASE_PATH"]
    conn = sqlite3.connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect_db()
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect_db(path) as conn:
        conn.executescript(SCHEMA)
        run_migrations(conn)
        conn.commit()


def column_names(conn, table):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def add_column_if_missing(conn, table, column, definition):
    if column not in column_names(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def migration_applied(conn, version):
    row = conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (version,)).fetchone()
    return bool(row)


def run_migrations(conn):
    conn.executescript(SCHEMA)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            parent_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (parent_id) REFERENCES folders (id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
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
        )
        """
    )

    add_column_if_missing(conn, "users", "storage_limit_gb", "REAL NOT NULL DEFAULT 5")
    add_column_if_missing(conn, "users", "storage_used_bytes", "INTEGER NOT NULL DEFAULT 0")
    add_column_if_missing(conn, "users", "storage_chat", "TEXT")
    add_column_if_missing(conn, "users", "is_banned", "INTEGER NOT NULL DEFAULT 0")
    add_column_if_missing(conn, "users", "role", "TEXT NOT NULL DEFAULT 'user'")
    add_column_if_missing(conn, "files", "folder_id", "INTEGER")
    add_column_if_missing(conn, "files", "telegram_chat_id", "TEXT")
    add_column_if_missing(conn, "files", "extension", "TEXT")
    add_column_if_missing(conn, "files", "original_filename", "TEXT")

    conn.execute(
        """
        UPDATE users
        SET storage_limit_gb = ROUND(CAST(quota_bytes AS REAL) / 1073741824, 2)
        WHERE quota_bytes IS NOT NULL AND storage_limit_gb = 2
        """
    )
    conn.execute("UPDATE users SET role = 'admin' WHERE is_admin = 1 AND role = 'user'")
    conn.execute(
        """
        UPDATE users
        SET storage_used_bytes = (
            SELECT COALESCE(SUM(file_size), 0)
            FROM files
            WHERE files.user_id = users.id
        )
        """
    )
    conn.execute(
        """
        UPDATE files
        SET original_filename = filename
        WHERE original_filename IS NULL
        """
    )
    conn.execute(
        """
        UPDATE files
        SET extension = lower(substr(filename, instr(filename, '.') + 1))
        WHERE extension IS NULL AND instr(filename, '.') > 0
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_files_user_uploaded ON files(user_id, uploaded_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_files_user_filename ON files(user_id, filename)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_files_user_folder ON files(user_id, folder_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_created ON upload_logs(created_at DESC)")
    conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES ('001_storage_roles_logs')")
    conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES ('002_per_user_telegram_storage')")
    if not migration_applied(conn, "003_default_quota_5gb"):
        five_gb = 5 * 1024 * 1024 * 1024
        conn.execute(
            """
            UPDATE users
            SET storage_limit_gb = 5, quota_bytes = ?
            WHERE storage_limit_gb = 2
            """,
            (five_gb,),
        )
        conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES ('003_default_quota_5gb')")


@contextmanager
def transaction():
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
