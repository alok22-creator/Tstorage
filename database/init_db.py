import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import Config
from picloud import bcrypt, create_app
from picloud.db import init_db, transaction


def main():
    parser = argparse.ArgumentParser(description="Initialize TCloud SQLite database.")
    parser.add_argument("--admin-email", help="Create or update an admin account with this email.")
    parser.add_argument("--admin-username", default="admin")
    parser.add_argument("--owner", action="store_true", help="Set the role to 'owner' instead of 'admin'.")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        init_db(Config.DATABASE_PATH)
        if args.admin_email:
            password = getpass.getpass("Admin password: ")
            if len(password) < 8:
                raise SystemExit("Password must be at least 8 characters.")
            password_hash = bcrypt.generate_password_hash(password).decode("utf-8")
            limit_gb = Config.DEFAULT_STORAGE_LIMIT_GB
            quota = int(limit_gb * 1024 * 1024 * 1024)
            role = 'owner' if args.owner else 'admin'
            with transaction() as db:
                db.execute(
                    """
                    INSERT INTO users (
                        username, email, password_hash, is_admin, quota_bytes,
                        storage_limit_gb, storage_used_bytes, role
                    )
                    VALUES (?, ?, ?, 1, ?, ?, 0, ?)
                    ON CONFLICT(email) DO UPDATE SET
                        username = excluded.username,
                        password_hash = excluded.password_hash,
                        is_admin = 1,
                        role = excluded.role
                    """,
                    (args.admin_username, args.admin_email.lower(), password_hash, quota, limit_gb, role),
                )
            print(f"User {args.admin_email} ready with role: {role}")
        else:
            print(f"Database ready: {Config.DATABASE_PATH}")


if __name__ == "__main__":
    main()
