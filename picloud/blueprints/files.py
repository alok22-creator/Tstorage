import uuid
from pathlib import Path

from flask import Blueprint, Response, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for

from picloud.db import get_db, transaction
from picloud.services.audit import log_event
from picloud.services.quota import can_store, limit_bytes, refresh_user_usage
from picloud.services.telegram_storage import TelegramStorage, TelegramStorageError
from picloud.utils.formatting import format_bytes
from picloud.utils.security import (
    allowed_file,
    allowed_mime,
    current_user,
    detect_mime,
    login_required,
    sanitize_filename,
)

files_bp = Blueprint("files", __name__)


SORTS = {
    "date": "uploaded_at",
    "name": "filename",
    "size": "file_size",
    "type": "extension",
}


def storage_used(user_id):
    row = get_db().execute("SELECT storage_used_bytes FROM users WHERE id = ?", (user_id,)).fetchone()
    return int(row["storage_used_bytes"] or 0)


def folder_for_user(folder_id, user_id):
    if not folder_id:
        return None
    return get_db().execute("SELECT * FROM folders WHERE id = ? AND user_id = ?", (folder_id, user_id)).fetchone()


def child_folders(user_id, folder_id):
    if folder_id:
        return get_db().execute(
            "SELECT * FROM folders WHERE user_id = ? AND parent_id = ? ORDER BY name COLLATE NOCASE",
            (user_id, folder_id),
        ).fetchall()
    return get_db().execute(
        "SELECT * FROM folders WHERE user_id = ? AND parent_id IS NULL ORDER BY name COLLATE NOCASE",
        (user_id,),
    ).fetchall()


def file_icon(file):
    mime = file["mime_type"] or ""
    ext = (file["extension"] or "").upper()[:4]
    if mime.startswith("image/"):
        return "IMG"
    if mime.startswith("video/"):
        return "VID"
    if mime.startswith("audio/"):
        return "AUD"
    if "pdf" in mime:
        return "PDF"
    if ext:
        return ext
    return "FILE"


def user_storage_chat(user):
    return (user["storage_chat"] or current_app.config["TELEGRAM_STORAGE_CHAT"] or "me").strip()


def file_storage_chat(record):
    return (record["telegram_chat_id"] or current_app.config["TELEGRAM_STORAGE_CHAT"] or "me").strip()


@files_bp.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    query = request.args.get("q", "").strip()
    folder_id = request.args.get("folder_id", type=int)
    sort = request.args.get("sort", "date")
    order = request.args.get("order", "desc")
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 40, type=int), 10), 80)

    current_folder = folder_for_user(folder_id, user["id"]) if folder_id else None
    if folder_id and not current_folder:
        flash("Folder not found.", "danger")
        return redirect(url_for("files.dashboard"))

    where = ["user_id = ?"]
    params = [user["id"]]
    if folder_id:
        where.append("folder_id = ?")
        params.append(folder_id)
    else:
        where.append("folder_id IS NULL")
    if query:
        where.append("filename LIKE ?")
        params.append(f"%{query}%")

    order_col = SORTS.get(sort, "uploaded_at")
    direction = "ASC" if order == "asc" else "DESC"
    total = get_db().execute(f"SELECT COUNT(*) AS count FROM files WHERE {' AND '.join(where)}", params).fetchone()["count"]
    offset = (page - 1) * per_page
    files = get_db().execute(
        f"""
        SELECT * FROM files
        WHERE {' AND '.join(where)}
        ORDER BY {order_col} {direction}
        LIMIT ? OFFSET ?
        """,
        [*params, per_page, offset],
    ).fetchall()

    recent = get_db().execute(
        "SELECT * FROM files WHERE user_id = ? ORDER BY uploaded_at DESC LIMIT 8",
        (user["id"],),
    ).fetchall()
    used = storage_used(user["id"])
    return render_template(
        "dashboard/index.html",
        user=user,
        files=files,
        folders=child_folders(user["id"], folder_id),
        current_folder=current_folder,
        recent=recent,
        query=query,
        used=used,
        quota=limit_bytes(user),
        total=total,
        page=page,
        per_page=per_page,
        sort=sort,
        order=order,
        format_bytes=format_bytes,
        file_icon=file_icon,
    )


@files_bp.route("/upload", methods=["POST"])
@login_required
def upload():
    user = current_user()
    uploaded = request.files.get("file")
    folder_id = request.form.get("folder_id", type=int)
    if folder_id and not folder_for_user(folder_id, user["id"]):
        return jsonify({"ok": False, "message": "Folder not found."}), 404
    if not uploaded or not uploaded.filename:
        return jsonify({"ok": False, "message": "Choose a file to upload."}), 400

    filename = sanitize_filename(uploaded.filename)
    if not allowed_file(filename):
        return jsonify({"ok": False, "message": "File type is not allowed."}), 400

    # Get file size without saving to a new local path
    uploaded.seek(0, 2)
    file_size = uploaded.tell()
    uploaded.seek(0)

    if not can_store(user, file_size):
        return jsonify({"ok": False, "message": "Storage quota exceeded."}), 413

    # MIME detection using extension and a small peek
    header = uploaded.read(2048)
    uploaded.seek(0)
    mime_type = detect_mime(None, filename, header=header)

    if not allowed_mime(mime_type):
        return jsonify({"ok": False, "message": f"MIME type is not allowed: {mime_type}"}), 400

    upload_id = request.form.get("upload_id")
    
    def progress_callback(current, total):
        if upload_id:
            from picloud.services.telegram_storage import TELEGRAM_UPLOAD_TRACKER
            TELEGRAM_UPLOAD_TRACKER[upload_id] = {
                "current": current,
                "total": total,
                "percent": round((current / total) * 100, 1) if total else 0
            }

    try:
        storage_chat = user_storage_chat(user)
        message_id = TelegramStorage().upload_file(
            uploaded,
            filename,
            storage_chat=storage_chat,
            owner_label=user["username"],
            progress_callback=progress_callback
        )
        
        if upload_id:
            from picloud.services.telegram_storage import TELEGRAM_UPLOAD_TRACKER
            TELEGRAM_UPLOAD_TRACKER.pop(upload_id, None)

        extension = Path(filename).suffix.lower().lstrip(".")
        with transaction() as db:
            cursor = db.execute(
                """
                INSERT INTO files (
                    user_id, folder_id, filename, telegram_message_id, telegram_chat_id, file_size,
                    mime_type, extension, original_filename
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user["id"], folder_id, filename, message_id, storage_chat, file_size, mime_type, extension, filename),
            )
            file_id = cursor.lastrowid
            db.execute(
                "UPDATE users SET storage_used_bytes = storage_used_bytes + ? WHERE id = ?",
                (file_size, user["id"]),
            )
            log_event("upload", user["id"], file_id, filename, file_size, conn=db)
        return jsonify({"ok": True, "message": f"{filename} uploaded to TCloud."})
    except TelegramStorageError as exc:
        if upload_id:
            from picloud.services.telegram_storage import TELEGRAM_UPLOAD_TRACKER
            TELEGRAM_UPLOAD_TRACKER.pop(upload_id, None)
        return jsonify({"ok": False, "message": str(exc)}), 503


@files_bp.route("/upload-progress/<upload_id>")
@login_required
def upload_progress(upload_id):
    from picloud.services.telegram_storage import TELEGRAM_UPLOAD_TRACKER
    data = TELEGRAM_UPLOAD_TRACKER.get(upload_id)
    if not data:
        return jsonify({"active": False})
    return jsonify({"active": True, **data})


def file_for_user(file_id):
    user = current_user()
    return get_db().execute(
        "SELECT * FROM files WHERE id = ? AND user_id = ?",
        (file_id, user["id"]),
    ).fetchone()




@files_bp.route("/files/<int:file_id>/download")
@login_required
def download(file_id):
    record = file_for_user(file_id)
    if not record:
        flash("File not found.", "danger")
        return redirect(url_for("files.dashboard"))
    try:
        log_event("download", current_user()["id"], record["id"], record["filename"], record["file_size"])
        stream = TelegramStorage().download_stream(record["telegram_message_id"], storage_chat=file_storage_chat(record))
        response = Response(stream, mimetype="application/octet-stream")
        response.headers["Content-Disposition"] = f"attachment; filename=\"{record['filename']}\""
        response.headers["Content-Length"] = record["file_size"]
        return response
    except TelegramStorageError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("files.dashboard"))


@files_bp.route("/files/<int:file_id>/preview")
@login_required
def preview(file_id):
    record = file_for_user(file_id)
    if not record:
        return "Not found", 404
    try:
        log_event("preview", current_user()["id"], record["id"], record["filename"], record["file_size"])
        stream = TelegramStorage().download_stream(record["telegram_message_id"], storage_chat=file_storage_chat(record))
        response = Response(stream, mimetype=record["mime_type"])
        response.headers["Content-Length"] = record["file_size"]
        # Add support for range requests? (Later)
        return response
    except TelegramStorageError as exc:
        return str(exc), 503


@files_bp.route("/files/<int:file_id>/rename", methods=["POST"])
@login_required
def rename(file_id):
    record = file_for_user(file_id)
    if not record:
        flash("File not found.", "danger")
        return redirect(url_for("files.dashboard"))
    new_name = sanitize_filename(request.form.get("filename", ""))
    if not allowed_file(new_name):
        flash("Use a supported file extension.", "danger")
        return redirect(url_for("files.dashboard", folder_id=record["folder_id"]))
    with transaction() as db:
        db.execute(
            "UPDATE files SET filename = ?, extension = ? WHERE id = ? AND user_id = ?",
            (new_name, Path(new_name).suffix.lower().lstrip("."), file_id, current_user()["id"]),
        )
        log_event("rename", current_user()["id"], file_id, new_name, record["file_size"], conn=db)
    flash("File renamed.", "success")
    return redirect(url_for("files.dashboard", folder_id=record["folder_id"]))


@files_bp.route("/files/<int:file_id>/delete", methods=["POST"])
@login_required
def delete(file_id):
    record = file_for_user(file_id)
    if not record:
        flash("File not found.", "danger")
        return redirect(url_for("files.dashboard"))
    with transaction() as db:
        log_event("delete", current_user()["id"], record["id"], record["filename"], record["file_size"], conn=db)
        db.execute("DELETE FROM files WHERE id = ? AND user_id = ?", (file_id, current_user()["id"]))
        db.execute(
            "UPDATE users SET storage_used_bytes = MAX(storage_used_bytes - ?, 0) WHERE id = ?",
            (record["file_size"], current_user()["id"]),
        )
    flash(f"{record['filename']} removed from TCloud.", "info")
    return redirect(url_for("files.dashboard", folder_id=record["folder_id"]))


@files_bp.route("/folders", methods=["POST"])
@login_required
def create_folder():
    user = current_user()
    name = sanitize_filename(request.form.get("name", "")).replace(".", "")
    parent_id = request.form.get("parent_id", type=int)
    if parent_id and not folder_for_user(parent_id, user["id"]):
        flash("Parent folder not found.", "danger")
        return redirect(url_for("files.dashboard"))
    if not name:
        flash("Folder name is required.", "danger")
        return redirect(url_for("files.dashboard", folder_id=parent_id))
    with transaction() as db:
        db.execute(
            "INSERT INTO folders (user_id, name, parent_id) VALUES (?, ?, ?)",
            (user["id"], name[:120], parent_id),
        )
        log_event("folder_create", user["id"], None, name, 0, conn=db)
    flash("Folder created.", "success")
    return redirect(url_for("files.dashboard", folder_id=parent_id))


@files_bp.route("/folders/<int:folder_id>/rename", methods=["POST"])
@login_required
def rename_folder(folder_id):
    user = current_user()
    folder = folder_for_user(folder_id, user["id"])
    if not folder:
        flash("Folder not found.", "danger")
        return redirect(url_for("files.dashboard"))
    name = sanitize_filename(request.form.get("name", "")).replace(".", "")
    if not name:
        flash("Folder name is required.", "danger")
        return redirect(url_for("files.dashboard", folder_id=folder_id))
    with transaction() as db:
        db.execute("UPDATE folders SET name = ? WHERE id = ? AND user_id = ?", (name[:120], folder_id, user["id"]))
        log_event("folder_rename", user["id"], None, name, 0, conn=db)
    flash("Folder renamed.", "success")
    return redirect(url_for("files.dashboard", folder_id=folder_id))


@files_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()
    if request.method == "POST":
        flash("Profile settings saved locally. Password changes can be added from this screen.", "success")
        return redirect(url_for("files.profile"))
    return render_template("dashboard/profile.html", user=user, used=storage_used(user["id"]), quota=limit_bytes(user), format_bytes=format_bytes)
