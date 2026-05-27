from flask import request

from picloud.db import get_db
from picloud.utils.security import client_ip


def log_event(action, user_id=None, file_id=None, filename=None, file_size=0, conn=None):
    db = conn or get_db()
    db.execute(
        """
        INSERT INTO upload_logs (user_id, file_id, action, filename, file_size, ip_address, user_agent)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            file_id,
            action,
            filename,
            file_size or 0,
            client_ip(),
            request.headers.get("User-Agent", "")[:250],
        ),
    )
    if conn is None:
        db.commit()
