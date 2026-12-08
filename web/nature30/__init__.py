import logging
import os
from urllib.parse import urlparse

from flask import Flask
from flask_wtf.csrf import CSRFProtect

from .sessions import SQLiteSessionInterface

csrf = CSRFProtect()


def _url(value, name, internal_http=False):
    parsed = urlparse(value)
    # Plain HTTP is accepted only for a bare Docker service name (no dot, e.g. http://api:8000).
    internal = (internal_http and parsed.scheme == "http" and parsed.hostname
                and "." not in parsed.hostname and parsed.hostname != "localhost")
    if (not (parsed.scheme == "https" or internal) or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise ValueError(f"{name} doit être une URL HTTPS absolue sans identifiants, requête ni fragment")
    return value.rstrip("/")


def create_app(config=None):
    app = Flask(__name__)
    app.logger.setLevel(logging.INFO)
    config = config or {}
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("WEB_SECRET_KEY"),
        OIDC_ISSUER=os.environ.get("OIDC_ISSUER"),
        OIDC_CLIENT_ID=os.environ.get("OIDC_CLIENT_ID"),
        OIDC_CLIENT_SECRET=os.environ.get("OIDC_CLIENT_SECRET"),
        OIDC_REDIRECT_URI=os.environ.get("OIDC_REDIRECT_URI"),
        API_BASE_URL=os.environ.get("API_BASE_URL"),
        SESSION_DB_PATH=os.environ.get("SESSION_DB_PATH"),
        DEMO_MODE=os.environ.get("DEMO_MODE", "").strip().lower() == "true",
        DEMO_CLIENT_ID="nature30-demo",
        DEMO_CLIENT_SECRET=os.environ.get("DEMO_CLIENT_SECRET"),
        SESSION_COOKIE_NAME="__Host-nature30",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=1800,
        WTF_CSRF_TIME_LIMIT=1800,
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    app.config.update(config)
    for key in ("SECRET_KEY", "OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_REDIRECT_URI", "API_BASE_URL", "SESSION_DB_PATH"):
        if not app.config.get(key):
            raise ValueError(f"Configuration obligatoire manquante : {key}")
    if app.config["DEMO_MODE"] and not app.config.get("DEMO_CLIENT_SECRET"):
        raise ValueError("DEMO_MODE exige DEMO_CLIENT_SECRET")
    if len(app.config["SECRET_KEY"].encode()) < 32:
        raise ValueError("WEB_SECRET_KEY doit contenir au moins 32 octets")
    for key in ("OIDC_ISSUER", "OIDC_REDIRECT_URI", "API_BASE_URL"):
        app.config[key] = _url(app.config[key], key, internal_http=key == "API_BASE_URL")
    if urlparse(app.config["OIDC_REDIRECT_URI"]).path != "/auth/callback":
        raise ValueError("OIDC_REDIRECT_URI doit se terminer par /auth/callback")

    app.session_interface = SQLiteSessionInterface(app.config["SESSION_DB_PATH"])
    csrf.init_app(app)

    from .routes import bp
    app.register_blueprint(bp)

    @app.after_request
    def security_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    return app
