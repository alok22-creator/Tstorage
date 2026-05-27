from functools import wraps
from pathlib import Path

from flask import current_app, flash, redirect, request, session, url_for
from werkzeug.utils import secure_filename

from picloud.db import get_db


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login"))
        if user["is_banned"]:
            session.clear()
            flash("This account is currently banned.", "danger")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user or user["role"] not in ("admin", "owner"):
            flash("Admin access is required.", "danger")
            return redirect(url_for("files.dashboard"))
        return view(*args, **kwargs)

    return wrapped


def sanitize_filename(filename):
    safe = secure_filename(filename or "")
    return safe[:180] if safe else "upload.bin"


def allowed_file(filename):
    suffix = Path(filename).suffix.lower().lstrip(".")
    allowed = current_app.config["ALLOWED_EXTENSIONS"]
    return bool(suffix) and suffix in allowed


def detect_mime(file_path, fallback_filename="", header=None):
    guessed, _encoding = __import__("mimetypes").guess_type(fallback_filename)
    if guessed:
        return guessed

    if not file_path and not header:
        return "application/octet-stream"

    try:
        if not header and file_path:
            with open(file_path, "rb") as handle:
                header = handle.read(2048)
        
        if not header:
            return "application/octet-stream"

        if header.startswith(b"\x89PNG"):
            return "image/png"
        if header.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if header.startswith(b"GIF8"):
            return "image/gif"
        if header.startswith(b"%PDF"):
            return "application/pdf"
        if header[4:12] == b"ftypisom" or header[4:8] == b"ftyp":
            return "video/mp4"
    except Exception:
        pass
    return "application/octet-stream"


def allowed_mime(mime_type):
    prefixes = current_app.config["ALLOWED_MIME_PREFIXES"]
    explicit = current_app.config["ALLOWED_MIME_TYPES"]
    return mime_type in explicit or any(mime_type.startswith(prefix) for prefix in prefixes)


def client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"
