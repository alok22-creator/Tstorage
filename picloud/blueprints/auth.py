from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from picloud import bcrypt
from picloud.db import get_db, transaction
from picloud.utils.captcha import generate_captcha, validate_captcha

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/")
def index():
    if session.get("user_id"):
        return redirect(url_for("files.dashboard"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        captcha = request.form.get("captcha", "")

        if len(username) < 3 or len(password) < 8 or "@" not in email:
            flash("Use a valid email, a 3+ character username, and an 8+ character password.", "danger")
            return render_template("auth/signup.html", captcha_question=generate_captcha())

        if current_app.config["ENABLE_CAPTCHA"] and not validate_captcha(captcha):
            flash("Captcha did not match. Please try again.", "danger")
            return render_template("auth/signup.html", captcha_question=generate_captcha())

        password_hash = bcrypt.generate_password_hash(password).decode("utf-8")
        limit_gb = current_app.config["DEFAULT_STORAGE_LIMIT_GB"]
        quota_bytes = int(limit_gb * 1024 * 1024 * 1024)

        try:
            with transaction() as db:
                cursor = db.execute(
                    """
                    INSERT INTO users (
                        username, email, password_hash, quota_bytes, storage_limit_gb,
                        storage_used_bytes, role, is_admin
                    )
                    VALUES (?, ?, ?, ?, ?, 0, 'user', 0)
                    """,
                    (username, email, password_hash, quota_bytes, limit_gb),
                )
                user_id = cursor.lastrowid
            session.clear()
            session["user_id"] = user_id
            session["is_admin"] = False
            flash("Account created. Welcome to TCloud.", "success")
            return redirect(url_for("files.dashboard"))
        except Exception:
            flash("That username or email is already registered.", "danger")

    return render_template("auth/signup.html", captcha_question=generate_captcha())


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and user["is_banned"]:
            flash("This account is currently banned.", "danger")
            return render_template("auth/login.html")
        if user and bcrypt.check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["is_admin"] = user["role"] in ("admin", "owner")
            session["is_owner"] = user["role"] == "owner"
            flash("Signed in successfully.", "success")
            return redirect(url_for("files.dashboard"))
        flash("Invalid email or password.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))
