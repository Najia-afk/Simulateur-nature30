"""In-process front/API contract test: no HTTP services are started."""
import re
import sys
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

pytest.importorskip("sqlalchemy")
jwt = pytest.importorskip("jwt")

from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "web"))

from api.app import create_app as create_api
from api.models import Base, PublicationState
from api.seed import seed
from nature30 import create_app as create_web


@pytest.mark.parametrize(("kind", "target", "parameters"), [
    ("recruitment", "team:11", {"monthly_salary": "8000.00", "etp": "1.00"}),
    ("retirement", "employee:101", {}),
    ("activity_change", "employee:101", {"etp": "0.80"}),
    ("salary_adjustment", "team:11", {"percent": "-5.25"}),
    ("temporary_staff", "team:11", {"monthly_salary": "6000.00", "etp": "0.50"}),
    ("external_service", "team:11", {"monthly_cost": "2000.00"}),
])
def test_real_api_scenario_create_preview_and_isolation(store, monkeypatch, kind, target, parameters):
    issuer = "https://iam.example/realms/nature"
    api_app = create_api({"TESTING": True, "DATABASE_URL": "sqlite://", "OIDC_ISSUER": issuer, "OIDC_AUDIENCE": "nature-api"})
    engine = api_app.extensions["engine"]
    Base.metadata.create_all(engine)
    with api_app.extensions["db_factory"]() as db:
        seed(db, date(2026, 1, 1))
        db.add(PublicationState(id=1, version=0))
        db.commit()
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    api_app.extensions["jwks"] = SimpleNamespace(
        get_signing_key_from_jwt=lambda token: SimpleNamespace(key=private_key.public_key())
    )
    web_app = create_web({
        "TESTING": True, "SECRET_KEY": "test-key-not-used-in-production-123456789",
        "OIDC_ISSUER": issuer, "OIDC_CLIENT_ID": "web", "OIDC_CLIENT_SECRET": None,
        "OIDC_REDIRECT_URI": "https://web.example/auth/callback",
        "API_BASE_URL": "https://api.example", "SESSION_DB_PATH": str(store / "sessions.sqlite"),
    })
    api_client = api_app.test_client()

    def request_api(method, url, **kwargs):
        assert url.startswith("https://api.example/")
        response = api_client.open(
            url.removeprefix("https://api.example"), method=method,
            query_string=kwargs["params"], json=kwargs["json"],
            headers={"Authorization": kwargs["headers"]["Authorization"]},
        )
        result = requests.Response()
        result.status_code, result.url = response.status_code, url
        result._content, result._content_consumed = response.data, True
        return result

    monkeypatch.setattr(requests, "request", request_api)

    def client_for(roles, department, subject="user-1"):
        client = web_app.test_client()
        token = jwt.encode({"iss": issuer, "aud": "nature-api", "sub": subject,
                            "exp": int(time.time()) + 300, "realm_access": {"roles": roles},
                            "department_id": department}, private_key, algorithm="RS256")
        with client.session_transaction(base_url="https://web.example") as stored:
            stored["access_token"] = token
            stored["expires_at"] = time.time() + 300
        return client

    manager = client_for(["manager"], 1)
    if kind == "recruitment":
        staff_page = manager.get(
            "/effectifs?department_id=1&search=Rochat&limit=1", base_url="https://web.example"
        )
        assert staff_page.status_code == 200 and b"Isabelle Rochat" in staff_page.data
        assert "1 résultat".encode() in staff_page.data
    form = manager.get("/scenarios/new", base_url="https://web.example")
    assert form.status_code == 200 and "Isabelle Rochat".encode() in form.data
    csrf = re.search(rb'name="csrf_token" value="([^"]+)"', form.data).group(1).decode()
    data = {"csrf_token": csrf, "department_id": "1", "name": "Renfort", "reason": "Besoin fictif",
            "kind": kind, "target": target,
            "start_date": "2026-02-01" if kind == "retirement" else "2026-01-16",
            "end_date": "2027-12-31" if kind == "retirement" else "2026-12-31", **parameters}
    if kind == "recruitment":
        invalid = dict(data, monthly_salary="1000001")
        denied = manager.post("/scenarios/new", data=invalid, base_url="https://web.example",
                              headers={"Referer": "https://web.example/scenarios/new"})
        assert denied.status_code == 400 and b"1000001" in denied.data
    created = manager.post("/scenarios/new", data=data, base_url="https://web.example",
                           headers={"Referer": "https://web.example/scenarios/new"})
    assert created.status_code == 302
    preview = manager.get(created.location, base_url="https://web.example")
    assert preview.status_code == 200 and "janv. 2026".encode() in preview.data
    if kind == "recruitment":
        assert "4\u2019955</td>".encode() in preview.data  # 4 954.84 shown rounded to the franc
        headers = {"Referer": "https://web.example/scenarios"}
        submit = manager.post("/scenarios/1/submit", data={"csrf_token": csrf}, headers=headers, base_url="https://web.example")
        assert submit.status_code == 200 and b"Renfort" in submit.data
        assert manager.post("/scenarios/1/submit", data={"csrf_token": csrf, "confirm": "yes"},
                            headers=headers, base_url="https://web.example").status_code == 302
        finance = client_for(["finance"], 1, "finance")
        page = finance.get("/scenarios", base_url="https://web.example")
        finance_csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
        decision = {"csrf_token": finance_csrf, "decision": "approve", "reason": "Validé"}
        confirm = finance.post("/scenarios/1/decision", data=decision, headers=headers, base_url="https://web.example")
        assert confirm.status_code == 200 and b"Renfort" in confirm.data and b"Besoin fictif" in confirm.data
        decision["confirm"] = "yes"
        assert finance.post("/scenarios/1/decision", data=decision, headers=headers, base_url="https://web.example").status_code == 302
        fields = {"csrf_token": finance_csrf, "offset": "0", "scenario_id": "1"}
        stacked = finance.post("/reconciliations/stack", data=fields, headers=headers,
                               base_url="https://web.example")
        assert stacked.status_code == 302
        fields = {"csrf_token": finance_csrf, "offset": "0", "mode": "scenarios"}
        prepare = finance.post("/reconciliations/prepare", data=fields, headers=headers, base_url="https://web.example")
        assert prepare.status_code == 200 and b"Renfort" in prepare.data
        published = finance.post("/reconciliations/confirm",
                                 data={"csrf_token": finance_csrf, "confirm": "yes",
                                       "confirmation_id": re.search(
                                           rb'name="confirmation_id" value="([^"]+)"', prepare.data
                                       ).group(1).decode()},
                                 headers=headers, base_url="https://web.example")
        assert published.status_code == 200 and b"Version 1" in published.data
        dashboard = finance.get("/?department_id=1", base_url="https://web.example")
        assert dashboard.status_code == 200 and "Publication · version 1".encode() in dashboard.data
    assert manager.get("/scenarios/new?department_id=2", base_url="https://web.example").status_code == 403
    assert manager.get("/scenarios/1/preview?department_id=2", base_url="https://web.example").status_code == 403
    assert manager.get("/scenarios/999/preview?department_id=1", base_url="https://web.example").status_code == 404
    employee = client_for([], 1)
    assert employee.get("/scenarios/new", base_url="https://web.example").status_code == 403
    assert employee.get(created.location, base_url="https://web.example").status_code == 403
    engine.dispose()
