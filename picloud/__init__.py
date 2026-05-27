from pathlib import Path
import logging
from logging.handlers import RotatingFileHandler

from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from flask_bcrypt import Bcrypt
from flask_wtf import CSRFProtect

from config import Config

bcrypt = Bcrypt()
csrf = CSRFProtect()


def create_app(config_class=Config):
    project_root = Path(__file__).resolve().parent.parent
    app = Flask(
        __name__,
        instance_relative_config=False,
        template_folder=str(project_root / "templates"),
        static_folder=str(project_root / "static"),
    )
    app.config.from_object(config_class)

    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["DATABASE_PATH"]).parent.mkdir(parents=True, exist_ok=True)
    log_dir = Path(app.config["UPLOAD_FOLDER"]) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "tcloud.log", maxBytes=512_000, backupCount=3)
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)

    bcrypt.init_app(app)
    csrf.init_app(app)

    from picloud.blueprints.auth import auth_bp
    from picloud.blueprints.files import files_bp
    from picloud.blueprints.admin import admin_bp
    from picloud.db import close_db, init_db

    init_db(app.config["DATABASE_PATH"])
    app.teardown_appcontext(close_db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.context_processor
    def inject_globals():
        return {"app_name": "TCloud"}

    @app.errorhandler(413)
    def upload_too_large(_error):
        message = "File is larger than the configured TCloud upload limit."
        if request.accept_mimetypes.accept_json:
            return jsonify({"ok": False, "message": message}), 413
        return render_template("errors/simple.html", title="Upload too large", message=message), 413

    @app.errorhandler(CSRFError)
    def csrf_error(_error):
        message = "Your security token expired. Refresh the page and try again."
        if request.accept_mimetypes.accept_json:
            return jsonify({"ok": False, "message": message}), 400
        return render_template("errors/simple.html", title="Security check failed", message=message), 400

    return app
