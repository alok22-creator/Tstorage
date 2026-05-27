import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)


def project_path(value, default):
    raw = Path(os.getenv(value, default))
    return str(raw if raw.is_absolute() else BASE_DIR / raw)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-before-production")
    DATABASE_PATH = project_path("DATABASE_PATH", "database/tcloud.sqlite3")
    UPLOAD_FOLDER = project_path("UPLOAD_FOLDER", "uploads")
    MAX_CONTENT_LENGTH = None
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    WTF_CSRF_TIME_LIMIT = None

    TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID")
    TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")
    TELEGRAM_PHONE_NUMBER = os.getenv("TELEGRAM_PHONE_NUMBER")
    TELEGRAM_STORAGE_CHAT = os.getenv("TELEGRAM_STORAGE_CHAT", "me")
    TELEGRAM_SESSION_NAME = os.getenv("TELEGRAM_SESSION_NAME", "tcloud_owner")

    DEFAULT_STORAGE_LIMIT_GB = float(os.getenv("DEFAULT_STORAGE_LIMIT_GB", "5"))
    ENABLE_CAPTCHA = os.getenv("ENABLE_CAPTCHA", "true").lower() == "true"
    ALLOWED_EXTENSIONS = {
        "jpg", "jpeg", "png", "gif", "webp", "svg", "pdf", "txt", "md", "csv",
        "zip", "7z", "rar", "tar", "gz", "mp3", "wav", "mp4", "mov", "mkv",
        "doc", "docx", "xls", "xlsx", "ppt", "pptx", "json", "py", "js", "css",
        "html",
    }
    ALLOWED_MIME_PREFIXES = ("image/", "video/", "audio/", "text/")
    ALLOWED_MIME_TYPES = {
        "application/pdf",
        "application/zip",
        "application/x-7z-compressed",
        "application/x-rar-compressed",
        "application/gzip",
        "application/json",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/octet-stream",
    }
