import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web"))
from nature30 import create_app

KEY = "environment-secret-12345678901234567890"


@pytest.fixture
def config(store, monkeypatch):
    for key in ("WEB_SECRET_KEY", "OIDC_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    return {
        "TESTING": True,
        "OIDC_ISSUER": "https://iam.example/realms/nature",
        "OIDC_CLIENT_ID": "web",
        "OIDC_REDIRECT_URI": "https://web.example/auth/callback",
        "API_BASE_URL": "https://api.example",
        "SESSION_DB_PATH": str(store / "sessions.sqlite"),
    }


def test_secrets_come_from_environment(config, monkeypatch):
    monkeypatch.setenv("WEB_SECRET_KEY", KEY)
    monkeypatch.setenv("OIDC_CLIENT_SECRET", "confidential-secret")
    app = create_app(config)
    assert app.config["SECRET_KEY"] == KEY
    assert app.config["OIDC_CLIENT_SECRET"] == "confidential-secret"


def test_optional_public_client(config, monkeypatch):
    monkeypatch.setenv("WEB_SECRET_KEY", KEY)
    assert create_app(config).config["OIDC_CLIENT_SECRET"] is None


def test_missing_required_secret(config):
    with pytest.raises(ValueError, match="SECRET_KEY"):
        create_app(config)


def test_short_secret_rejected(config, monkeypatch):
    monkeypatch.setenv("WEB_SECRET_KEY", "too-short")
    with pytest.raises(ValueError, match="32"):
        create_app(config)


@pytest.mark.parametrize(("api_url", "accepted"), [
    ("http://api:8000", True),
    ("https://api.example", True),
    ("http://api.example", False),
    ("http://localhost:8000", False),
    ("http://user@api:8000", False),
])
def test_plain_http_only_for_internal_service_name(config, monkeypatch, api_url, accepted):
    monkeypatch.setenv("WEB_SECRET_KEY", KEY)
    config["API_BASE_URL"] = api_url
    if accepted:
        assert create_app(config).config["API_BASE_URL"] == api_url
    else:
        with pytest.raises(ValueError, match="API_BASE_URL"):
            create_app(config)


def test_oidc_urls_still_require_https(config, monkeypatch):
    monkeypatch.setenv("WEB_SECRET_KEY", KEY)
    config["OIDC_ISSUER"] = "http://iam/realms/nature"
    with pytest.raises(ValueError, match="OIDC_ISSUER"):
        create_app(config)
