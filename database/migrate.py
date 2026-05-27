import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import Config
from picloud.db import connect_db, run_migrations


def main():
    with connect_db(Config.DATABASE_PATH) as conn:
        run_migrations(conn)
        conn.commit()
    print(f"TCloud database migrated: {Config.DATABASE_PATH}")


if __name__ == "__main__":
    main()
