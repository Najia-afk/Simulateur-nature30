import io
import logging
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from api.app import create_app
from api.database import database_url

ISSUER = "https://keycloak.example/realms/nature30"
PASSWORD = "s3cr3t-pass"
POSTGRES_URL = f"postgresql+psycopg://app:{PASSWORD}@postgres:5432/app"


def test_health_endpoint():
    app = create_app({"DATABASE_URL": "sqlite://", "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": "api"})
    with app.test_client() as client:
        assert client.get("/health").get_json() == {"status": "ok"}
    app.extensions["engine"].dispose()


def test_postgres_url_keeps_password():
    assert database_url({"DATABASE_URL": POSTGRES_URL}).password == PASSWORD


@pytest.mark.parametrize("settings", [
    {}, {"DATABASE_URL": None}, {"DATABASE_URL": ""}, {"DATABASE_URL": "not a url"},
    {"DATABASE_URL": "mysql://example"},
])
def test_invalid_database_config_fails_closed(settings):
    with pytest.raises(ValueError):
        database_url(settings)


def test_alembic_reads_database_url_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", POSTGRES_URL)
    engine = create_engine("sqlite://")
    config = Config(str(Path("api") / "alembic.ini"))
    with patch("sqlalchemy.create_engine", return_value=engine) as factory:
        command.upgrade(config, "head")
    assert factory.call_args.args[0].password == PASSWORD


def test_offline_migration_does_not_write_password(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", POSTGRES_URL)
    output = io.StringIO()
    config = Config(str(Path("api") / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "head", sql=True)
    assert "CREATE TABLE" in output.getvalue()
    assert PASSWORD not in output.getvalue()


def test_caddy_publishes_only_the_governed_import_route_of_the_api():
    """The API stays private except POST /api/v1/roster/import from ADMIN_ALLOWED_IPS (scripts/import_golden.py)."""
    caddyfile = Path("deploy") / "Caddyfile"
    text = caddyfile.read_text(encoding="utf-8")
    golden = text[text.index("@golden_import {"):text.index("handle @golden_import")]
    assert "method POST" in golden and "path /api/v1/roster/import" in golden
    assert "remote_ip {$ADMIN_ALLOWED_IPS}" in golden
    api_block = text[text.index("@api path /api /api/*"):text.index("handle {")]
    assert "respond 404" in api_block
    assert text.index("handle @golden_import") < text.index("@api path /api /api/*") < text.index("reverse_proxy web:8000")


@pytest.mark.parametrize(("exception", "category"), [
    (RuntimeError("sensitive payload / fake token"), "application"),
    (SQLAlchemyError("sensitive payload / fake token"), "database"),
])
def test_unexpected_error_logs_correlation_without_details(caplog, exception, category):
    app = create_app({"DATABASE_URL": "sqlite://", "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": "api"})

    @app.get("/test-error")
    def fail():
        raise exception

    with caplog.at_level(logging.ERROR), app.test_client() as client:
        response = client.get("/test-error")
    assert response.status_code == 500
    assert response.get_json() == {"error": "internal error"}
    assert "unhandled_request_error" in caplog.text
    assert "category=" + category in caplog.text
    assert response.headers["X-Request-ID"] in caplog.text
    assert "sensitive payload" not in caplog.text
    assert "fake token" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
    app.extensions["engine"].dispose()
