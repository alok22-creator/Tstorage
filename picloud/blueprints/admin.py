from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from picloud.db import get_db, transaction
from picloud.services.audit import log_event
from picloud.services.quota import refresh_user_usage
from picloud.services.telegram_storage import TelegramAuthRequired, TelegramStorage, TelegramStorageError
from picloud.utils.formatting import format_bytes
from picloud.utils.security import admin_required, current_user, sanitize_filename

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/")
@admin_required
def dashboard():
    db = get_db()
    query = request.args.get("q", "").strip()
    file_query = request.args.get("file_q", "").strip()
    stats = db.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM users) AS total_users,
            (SELECT COUNT(*) FROM files) AS total_files,
            (SELECT COALESCE(SUM(file_size), 0) FROM files) AS total_storage,
            (SELECT COUNT(*) FROM users WHERE is_banned = 1) AS banned_users
        """
    ).fetchone()
    users_sql = """
        SELECT users.id, users.username, users.email, users.created_at, users.role,
               users.is_banned, users.storage_limit_gb, users.storage_used_bytes,
               users.storage_chat,
               (users.role == 'owner') AS is_owner_role,
               COUNT(files.id) AS file_count
        FROM users
        LEFT JOIN files ON files.user_id = users.id
    """
    params = []
    if query:
        users_sql += " WHERE users.username LIKE ? OR users.email LIKE ?"
        params.extend([f"%{query}%", f"%{query}%"])
    users_sql += " GROUP BY users.id ORDER BY users.storage_used_bytes DESC, users.created_at DESC"
    users = db.execute(users_sql, params).fetchall()

    largest_users = db.execute(
        """
        SELECT username, email, storage_used_bytes, storage_limit_gb, storage_chat
        FROM users
        ORDER BY storage_used_bytes DESC
        LIMIT 8
        """
    ).fetchall()
    upload_stats = db.execute(
        """
        SELECT date(created_at) AS day, COUNT(*) AS uploads, COALESCE(SUM(file_size), 0) AS bytes
        FROM upload_logs
        WHERE action = 'upload'
        GROUP BY date(created_at)
        ORDER BY day DESC
        LIMIT 14
        """
    ).fetchall()
    logs = db.execute(
        """
        SELECT upload_logs.*, users.username
        FROM upload_logs
        LEFT JOIN users ON users.id = upload_logs.user_id
        ORDER BY upload_logs.created_at DESC
        LIMIT 40
        """
    ).fetchall()

    files_params = []
    files_sql = """
        SELECT files.*, users.username
        FROM files
        JOIN users ON users.id = files.user_id
    """
    if file_query:
        files_sql += " WHERE files.filename LIKE ? OR users.username LIKE ?"
        files_params.extend([f"%{file_query}%", f"%{file_query}%"])
    files_sql += " ORDER BY files.uploaded_at DESC LIMIT 80"
    files = db.execute(files_sql, files_params).fetchall()

    telegram_status = TelegramStorage().status()
    return render_template(
        "admin/index.html",
        stats=stats,
        users=users,
        largest_users=largest_users,
        upload_stats=upload_stats,
        logs=logs,
        files=files,
        query=query,
        file_query=file_query,
        telegram_status=telegram_status,
        default_storage_chat=current_app.config["TELEGRAM_STORAGE_CHAT"],
        format_bytes=format_bytes,
    )


@admin_bp.route("/users/<int:user_id>/quota", methods=["POST"])
@admin_required
def update_quota(user_id):
    unlimited = request.form.get("unlimited") == "on"
    raw_limit = request.form.get("storage_limit_gb", "0")
    limit = -1 if unlimited else max(float(raw_limit or 0), 0.1)
    with transaction() as db:
        quota_bytes = 0 if limit < 0 else int(limit * 1024 * 1024 * 1024)
        db.execute(
            "UPDATE users SET storage_limit_gb = ?, quota_bytes = ? WHERE id = ?",
            (limit, quota_bytes, user_id),
        )
        log_event("admin_quota_update", current_user()["id"], None, f"user:{user_id}", 0, conn=db)
    flash("Storage limit updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/storage-chat", methods=["POST"])
@admin_required
def update_storage_chat(user_id):
    storage_chat = request.form.get("storage_chat", "").strip()
    with transaction() as db:
        db.execute("UPDATE users SET storage_chat = ? WHERE id = ?", (storage_chat or None, user_id))
        log_event("admin_storage_chat_update", current_user()["id"], None, f"user:{user_id}:{storage_chat or 'default'}", 0, conn=db)
    flash("User Telegram storage target updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/ban", methods=["POST"])
@admin_required
def toggle_ban(user_id):
    if user_id == current_user()["id"]:
        flash("You cannot ban your own admin account.", "danger")
        return redirect(url_for("admin.dashboard"))
    target_user = get_db().execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if target_user and target_user["role"] == "owner":
        flash("You cannot ban the system owner.", "danger")
        return redirect(url_for("admin.dashboard"))
    
    with transaction() as db:
        db.execute("UPDATE users SET is_banned = CASE is_banned WHEN 1 THEN 0 ELSE 1 END WHERE id = ?", (user_id,))
        log_event("admin_toggle_ban", current_user()["id"], None, f"user:{user_id}", 0, conn=db)
    flash("User ban status updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@admin_required
def update_role(user_id):
    role = request.form.get("role", "user")
    if role not in {"user", "admin"}:
        role = "user"
    target_user = get_db().execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if target_user and target_user["role"] == "owner":
        flash("You cannot change the role of the system owner.", "danger")
        return redirect(url_for("admin.dashboard"))

    with transaction() as db:
        db.execute(
            "UPDATE users SET role = ?, is_admin = ? WHERE id = ?",
            (role, 1 if role in ("admin", "owner") else 0, user_id),
        )
        log_event("admin_role_update", current_user()["id"], None, f"user:{user_id}:{role}", 0, conn=db)
    flash("Role updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/reset-usage", methods=["POST"])
@admin_required
def reset_usage(user_id):
    with transaction() as db:
        total = db.execute("SELECT COALESCE(SUM(file_size), 0) AS total FROM files WHERE user_id = ?", (user_id,)).fetchone()["total"]
        db.execute("UPDATE users SET storage_used_bytes = ? WHERE id = ?", (total, user_id))
        log_event("admin_reset_usage", current_user()["id"], None, f"user:{user_id}", total, conn=db)
    flash("Usage recalculated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user(user_id):
    if user_id == current_user()["id"]:
        flash("You cannot delete your own admin account.", "danger")
        return redirect(url_for("admin.dashboard"))
    target_user = get_db().execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if target_user and target_user["role"] == "owner":
        flash("You cannot delete the system owner.", "danger")
        return redirect(url_for("admin.dashboard"))

    with transaction() as db:
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        log_event("admin_delete_user", current_user()["id"], None, f"user:{user_id}", 0, conn=db)
    flash("User account deleted.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/files/<int:file_id>/delete", methods=["POST"])
@admin_required
def delete_file(file_id):
    remove_remote = request.form.get("remove_remote") == "on"
    record = get_db().execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if not record:
        flash("File not found.", "danger")
        return redirect(url_for("admin.dashboard"))
    if remove_remote:
        try:
            storage_chat = record["telegram_chat_id"] or current_app.config["TELEGRAM_STORAGE_CHAT"]
            TelegramStorage().delete_message(record["telegram_message_id"], storage_chat=storage_chat)
        except TelegramStorageError as exc:
            flash(f"Telegram delete failed: {exc}", "danger")
            return redirect(url_for("admin.dashboard"))
    with transaction() as db:
        log_event("admin_delete_file", current_user()["id"], file_id, record["filename"], record["file_size"], conn=db)
        db.execute("DELETE FROM files WHERE id = ?", (file_id,))
        refresh_user_usage(record["user_id"], conn=db)
    flash("File deleted.", "info")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/telegram/send-code", methods=["POST"])
@admin_required
def telegram_send_code():
    from flask import current_app

    phone = request.form.get("phone", "").strip() or current_app.config["TELEGRAM_PHONE_NUMBER"] or ""
    phone = phone.replace(" ", "")
    if not phone:
        flash("Telegram phone number is required.", "danger")
        return redirect(url_for("admin.dashboard"))
    try:
        session["telegram_phone"] = phone
        session["telegram_phone_code_hash"] = TelegramStorage().send_login_code(phone)
        flash("Telegram login code sent. Enter it below.", "success")
    except TelegramStorageError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/telegram/complete-login", methods=["POST"])
@admin_required
def telegram_complete_login():
    phone = session.get("telegram_phone")
    phone_code_hash = session.get("telegram_phone_code_hash")
    code = request.form.get("code", "").strip()
    password = request.form.get("password", "")
    if not phone or not phone_code_hash:
        flash("Send a Telegram code first.", "danger")
        return redirect(url_for("admin.dashboard"))
    try:
        TelegramStorage().complete_login(phone, phone_code_hash, code, password)
        session.pop("telegram_phone", None)
        session.pop("telegram_phone_code_hash", None)
        flash("Telegram owner session connected.", "success")
    except TelegramAuthRequired as exc:
        flash(str(exc), "warning")
    except TelegramStorageError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.dashboard"))
