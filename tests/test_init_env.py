import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("init_env", ROOT / "scripts" / "init_env.py")
init_env = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(init_env)


def test_generated_credentials_are_not_printed(tmp_path, monkeypatch, capsys):
    (tmp_path / ".env.example").write_text(
        "PUBLIC_HOST=example.invalid\n"
        "COMPOSE_FILE=compose.yaml\n"
        "DEMO_MODE=false\n"
        "WEB_SECRET_KEY=CHANGE_ME\n"
        "DEMO_PASSWORD_FINANCE=CHANGE_ME\n"
        "TRUST_CA_FILE=/etc/ssl/certs/ca-certificates.crt\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(init_env, "ROOT", tmp_path)
    monkeypatch.setattr(init_env.secrets, "token_urlsafe", lambda _length: "generated-secret")
    monkeypatch.setattr(sys, "argv", ["init_env.py", "--host", "nature30.example.org"])

    init_env.main()

    output = capsys.readouterr().out
    env_file = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "generated-secret" not in output
    assert "finance / hr" not in output
    assert "DEMO_PASSWORD_FINANCE=generated-secret" in env_file


def test_built_in_demo_accounts_start_disabled_and_sync_uses_demo_mode():
    realm = json.loads((ROOT / "deploy" / "keycloak" / "nature30-realm.json").read_text(encoding="utf-8"))
    demo_users = {"admin", "finance", "hr", "manager-finance", "manager-rh", "manager-it"}
    users = {user["username"]: user for user in realm["users"]}
    assert demo_users <= users.keys()
    assert all(users[name]["enabled"] is False for name in demo_users)

    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert "for username in admin finance hr manager-finance manager-rh manager-it; do" in compose
    assert '[ "$$DEMO_MODE" = "true" ] && state=true' in compose
