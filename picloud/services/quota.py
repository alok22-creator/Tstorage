from picloud.db import get_db


def limit_bytes(user):
    if float(user["storage_limit_gb"]) < 0:
        return None
    return int(float(user["storage_limit_gb"]) * 1024 * 1024 * 1024)


def can_store(user, incoming_size):
    limit = limit_bytes(user)
    if limit is None:
        return True
    return int(user["storage_used_bytes"]) + int(incoming_size) <= limit


def refresh_user_usage(user_id, conn=None):
    db = conn or get_db()
    total = db.execute(
        "SELECT COALESCE(SUM(file_size), 0) AS total FROM files WHERE user_id = ?",
        (user_id,),
    ).fetchone()["total"]
    db.execute("UPDATE users SET storage_used_bytes = ? WHERE id = ?", (total, user_id))
    if conn is None:
        db.commit()
    return int(total)
