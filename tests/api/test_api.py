from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from api.app import create_app
from api.auth import make_jwks_client
from api.models import AuditEvent, Base, Baseline, Department, Employee, Scenario, Team
from api.seed import seed
from api.roster import DEPARTMENTS, department_cost

ISSUER = "https://keycloak.example/realms/nature30"
AUDIENCE = "nature30-api"
FINANCE_COST = department_cost(DEPARTMENTS[0])


@pytest.fixture
def env():
    app = create_app({"TESTING": True, "DATABASE_URL": "sqlite://",
                      "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": AUDIENCE})
    Base.metadata.create_all(app.extensions["engine"])
    with app.extensions["db_factory"].begin() as session:
        seed(session, date(2026, 1, 1))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    app.extensions["jwks"] = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=key.public_key())
    )

    def token(roles, subject="actor", department=1, **overrides):
        claims = {"sub": subject, "iss": ISSUER, "aud": AUDIENCE,
                  "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                  "realm_access": {"roles": roles}, "department_id": department}
        claims.update(overrides)
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    yield app, app.test_client(), token
    app.extensions["engine"].dispose()


def draft(**changes):
    result = {"department_id": 1, "name": "Renfort", "reason": "Besoin fictif",
              "kind": "recruitment", "target_type": "team", "target_id": 11,
              "start_date": "2026-01-16", "end_date": "2026-02-28",
              "parameters": {"monthly_salary": "3100.00", "etp": "1.00"}}
    result.update(changes)
    return result


def test_seed_and_monthly_baseline(env):
    app, client, token = env
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Department)) == 3
        assert session.scalar(select(func.count()).select_from(Team)) == 11
        assert session.scalar(select(func.count()).select_from(Employee)) == 49
        assert session.scalar(select(func.count()).select_from(Employee).where(Employee.is_manager)) == 3
        assert session.scalar(select(func.count()).select_from(Baseline)) == 72
        assert session.scalar(select(func.sum(Employee.monthly_cost)).where(Employee.department_id == 1)) == FINANCE_COST
        with pytest.raises(ValueError):
            seed(session, date(2026, 1, 1))
    response = client.get("/api/v1/projections?department_id=1", headers=token(["manager"]))
    data = response.get_json()
    assert len(data["months"]) == 24
    assert Decimal(data["months"][0]["baseline"]) == FINANCE_COST
    assert Decimal(data["months"][0]["delta"]) == 0
    assert data["months"][-1]["month"] == "2027-12"
    assert response.headers["Cache-Control"] == "no-store"
    targets = client.get("/api/v1/targets?department_id=1", headers=token(["manager"])).get_json()
    assert targets["horizon"] == {"start": "2026-01-01", "end": "2027-12-31"}
    assert client.get("/health").status_code == 200


def test_init_demo_if_empty_is_idempotent(env):
    app, _client, _token = env
    result = app.test_cli_runner().invoke(args=["init-demo", "--start", "2026-01", "--if-empty"])
    assert result.exit_code == 0
    assert "nothing to do" in result.output
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Department)) == 3


def test_readiness_reports_database_state(env):
    app, client, _token = env
    assert client.get("/ready").get_json() == {"status": "ready"}
    with patch.object(app.extensions["engine"], "connect",
                      side_effect=OperationalError("SELECT 1", {}, Exception("down"))):
        response = client.get("/ready")
    assert response.status_code == 503 and response.get_json() == {"status": "unavailable"}
    assert client.get("/health").status_code == 200


def test_retirement_must_start_on_the_first_of_a_month(env):
    _, client, token = env
    body = draft(kind="retirement", target_type="employee", target_id=101, end_date="2027-12-31",
                 parameters={}, start_date="2026-03-15")
    response = client.post("/api/v1/scenarios", json=body, headers=token(["manager"]))
    assert response.status_code == 400 and "first day of a month" in response.get_json()["error"]
    assert client.post("/api/v1/scenarios", json=dict(body, start_date="2026-03-01"),
                       headers=token(["manager"])).status_code == 201


def test_simulation_events_are_audited_under_the_administrator(env):
    app, client, token = env
    url = "/api/v1/identity/simulations"
    assert client.post(url, json={"action": "start", "persona": "finance"}, headers=token(["finance"])).status_code == 403
    assert client.post(url, json={"action": "begin", "persona": "finance"}, headers=token(["admin"])).status_code == 400
    assert client.post(url, json={"action": "start", "persona": "Fin ance"}, headers=token(["admin"])).status_code == 400
    admin = token(["admin"], subject="admin-sub")
    assert client.post(url, json={"action": "start", "persona": "finance"}, headers=admin).status_code == 201
    assert client.post(url, json={"action": "end", "persona": "finance"}, headers=admin).status_code == 201
    with app.extensions["db_factory"]() as session:
        events = session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [(e.actor, e.action, e.target) for e in events] == [
            ("admin-sub", "identity.simulate", "persona:finance"),
            ("admin-sub", "identity.restore", "persona:finance"),
        ]


def test_jwt_validation_and_role_isolation(env):
    _, client, token = env
    url = "/api/v1/projections?department_id=1"
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get(url, headers=token(["finance"], aud="wrong")).status_code == 401
    assert client.get(url, headers=token(["finance"], iss=ISSUER + "/wrong")).status_code == 401
    assert client.get(url, headers=token(["finance"], exp=datetime.now(timezone.utc) - timedelta(seconds=1))).status_code == 401
    assert client.get(url, headers=token(["finance"], sub="")).status_code == 401
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "x",
                      "exp": datetime.now(timezone.utc) + timedelta(minutes=1)}, other, algorithm="RS256")
    assert client.get(url, headers={"Authorization": "Bearer " + bad}).status_code == 401
    assert client.get(url, headers=token(["employee"])).status_code == 403
    assert client.get(url, headers=token(["manager"], department=2)).status_code == 403
    assert client.get(url, headers=token(["manager"], department=None)).status_code == 403
    assert client.get(url, headers=token(["hr"])).status_code == 200
    assert client.get(url, headers=token(["finance"])).status_code == 200
    response = client.get("/api/v1/departments", headers=token(["manager"], department=2))
    assert response.get_json()["departments"] == [{"id": 2, "name": "RH"}]
    assert len(client.get("/api/v1/departments", headers=token(["hr"])).get_json()["departments"]) == 3
    assert client.get("/api/v1/targets?department_id=2", headers=token(["manager"])).status_code == 403
    assert client.get("/api/v1/scenarios?department_id=2", headers=token(["manager"])).status_code == 403


def test_workflow_preview_no_implicit_publication(env):
    app, client, token = env
    manager = token(["manager"], subject="manager")
    finance = token(["finance"], subject="reviewer")
    created = client.post("/api/v1/scenarios", json=draft(), headers=manager)
    assert created.status_code == 201
    scenario_id = created.get_json()["scenario"]["id"]
    detail = client.get(f"/api/v1/scenarios/{scenario_id}", headers=finance)
    assert detail.status_code == 200 and detail.get_json()["scenario"]["reason"] == "Besoin fictif"
    assert client.get(f"/api/v1/scenarios/{scenario_id}", headers=token(["manager"], department=2)).status_code == 404
    assert client.get(f"/api/v1/scenarios/{scenario_id}").status_code == 401
    preview = client.get(f"/api/v1/projections?department_id=1&scenario_id={scenario_id}", headers=manager)
    assert preview.get_json()["months"][0]["delta"] == "1920.00"
    assert preview.get_json()["months"][1]["delta"] == "3720.00"
    assert client.get(f"/api/v1/projections?department_id=2&scenario_id={scenario_id}",
                      headers=token(["manager"], department=2)).status_code == 404
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision",
                       json={"decision": "approve", "reason": ""}, headers=finance).status_code == 409
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=token(["manager"], subject="other")).status_code == 403
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=manager).status_code == 200
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=manager).status_code == 409
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision",
                       json={"decision": "approve", "reason": ""}, headers=token(["finance", "manager"], subject="manager")).status_code == 403
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision",
                       json={"decision": "reject", "reason": " "}, headers=finance).status_code == 400
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision",
                       json={"decision": "approve", "reason": "ok"}, headers=finance).status_code == 200
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision",
                       json={"decision": "reject", "reason": "no"}, headers=finance).status_code == 409
    assert Decimal(client.get("/api/v1/projections?department_id=1", headers=finance).get_json()["months"][0]["delta"]) == 0
    with app.extensions["db_factory"]() as session:
        events = session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [e.action for e in events] == ["scenario.create", "scenario.submit", "scenario.approved"]
        assert events[-1].actor == "reviewer"


@pytest.mark.parametrize(("changes", "expected"), [
    ({"kind": "retirement", "target_type": "employee", "target_id": 101,
      "start_date": "2026-01-01", "end_date": "2027-12-31", "parameters": {}}, "-16800.00"),
    ({"kind": "activity_change", "target_type": "employee", "target_id": 101,
      "start_date": "2026-01-01", "parameters": {"etp": "0.50"}}, "-8400.00"),
    ({"kind": "salary_adjustment", "target_type": "employee", "target_id": 101,
      "start_date": "2026-01-01", "parameters": {"percent": "10"}}, "1680.00"),
    ({"kind": "temporary_staff", "start_date": "2026-01-01",
      "parameters": {"monthly_salary": "1000", "etp": "0.50"}}, "600.00"),
    ({"kind": "external_service", "start_date": "2026-01-01",
      "parameters": {"monthly_cost": "1000"}}, "1000.00"),
])
def test_other_scenarios(env, changes, expected):
    _, client, token = env
    headers = token(["manager"])
    response = client.post("/api/v1/scenarios", json=draft(**changes), headers=headers)
    assert response.status_code == 201, response.get_json()
    scenario_id = response.get_json()["scenario"]["id"]
    month = client.get(f"/api/v1/projections?department_id=1&scenario_id={scenario_id}",
                       headers=headers).get_json()["months"][0]
    assert month["delta"] == expected
    if changes["kind"] == "external_service":
        assert month["delta_external"] == expected
        assert Decimal(month["delta_nature30"]) == 0


@pytest.mark.parametrize("changes", [
    {"department_id": 2}, {"target_id": 21}, {"kind": []},
    {"start_date": "2025-12-01"}, {"end_date": "2028-01-01"},
    {"parameters": {"monthly_salary": "-1", "etp": "1"}},
    {"parameters": {"monthly_salary": 1.5, "etp": "1"}},
    {"parameters": {"monthly_salary": "1000", "etp": "2"}},
    {"reason": ""}, {"name": None},
])
def test_invalid_or_out_of_scope_scenarios(env, changes):
    _, client, token = env
    response = client.post("/api/v1/scenarios", json=draft(**changes), headers=token(["manager"]))
    assert response.status_code in (400, 403)


def test_required_audit_failure_rolls_back(env):
    app, client, token = env
    def fail_audit(session, _flush_context, _instances):
        if any(isinstance(item, AuditEvent) for item in session.new):
            raise RuntimeError("audit unavailable")
    event.listen(Session, "before_flush", fail_audit)
    try:
        response = client.post("/api/v1/scenarios", json=draft(), headers=token(["manager"]))
        assert response.status_code == 500
        assert response.get_json() == {"error": "internal error"}
    finally:
        event.remove(Session, "before_flush", fail_audit)
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Scenario)) == 0


def test_migration_creates_working_schema():
    app = create_app({"TESTING": True, "DATABASE_URL": "sqlite://",
                      "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": AUDIENCE})
    engine = app.extensions["engine"]
    config = Config(str(Path("api") / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    with app.extensions["db_factory"].begin() as session:
        seed(session, date(2026, 1, 1))
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Baseline)) == 72
    engine.dispose()


def test_rejection_revocation_and_pagination(env):
    _, client, token = env
    manager = token(["manager"], subject="manager")
    finance = token(["finance"], subject="reviewer")
    for name in ("One", "Two"):
        assert client.post("/api/v1/scenarios", json=draft(name=name), headers=manager).status_code == 201
    page = client.get("/api/v1/scenarios?limit=1", headers=finance).get_json()
    assert len(page["scenarios"]) == 1 and page["next_offset"] == 1
    assert len(client.get("/api/v1/scenarios?limit=1&offset=1", headers=finance).get_json()["scenarios"]) == 1
    assert client.get("/api/v1/scenarios?limit=101", headers=finance).status_code == 400
    assert client.get("/api/v1/scenarios", headers=token(["employee"], subject="manager")).status_code == 403
    scenario_id = page["scenarios"][0]["id"]
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=manager).status_code == 200
    result = client.post(f"/api/v1/scenarios/{scenario_id}/decision",
                         json={"decision": "reject", "reason": "Non retenu"}, headers=finance)
    assert result.get_json()["scenario"]["status"] == "rejected"


def test_scenario_list_is_scoped(env):
    _, client, token = env
    for dept in (1, 2):
        response = client.post("/api/v1/scenarios", headers=token(["manager"], department=dept),
                               json=draft(department_id=dept, target_id=dept * 10 + 1))
        assert response.status_code == 201
    for dept in (1, 2):
        rows = client.get("/api/v1/scenarios",
                          headers=token(["manager"], department=dept)).get_json()["scenarios"]
        assert [row["department_id"] for row in rows] == [dept]
    assert len(client.get("/api/v1/scenarios", headers=token(["finance"])).get_json()["scenarios"]) == 2
    assert client.post("/api/v1/scenarios/2147483648/submit",
                       headers=token(["finance"])).status_code == 404


def test_seed_reproducibility(env):
    app, _, _token = env
    other = create_app({"TESTING": True, "DATABASE_URL": "sqlite://",
                        "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": AUDIENCE})
    Base.metadata.create_all(other.extensions["engine"])
    with other.extensions["db_factory"].begin() as session:
        seed(session, date(2026, 1, 1))
    with app.extensions["db_factory"]() as a, other.extensions["db_factory"]() as b:
        def amounts(session):
            return [(row.department_id, row.month, row.amount) for row in session.scalars(
                select(Baseline).order_by(Baseline.department_id, Baseline.month))]
        assert amounts(a) == amounts(b)
    other.extensions["engine"].dispose()


def test_real_jwks_client_decodes_signed_token(env):
    app, client, _token = env
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update({"kid": "demo-key", "use": "sig", "alg": "RS256"})
    app.extensions["jwks"] = make_jwks_client(ISSUER)
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "reviewer",
              "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
              "realm_access": {"roles": ["finance"]}}
    signed = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "demo-key"})
    with patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(
            json.dumps({"keys": [public]}).encode())) as fetch:
        response = client.get("/api/v1/departments", headers={"Authorization": "Bearer " + signed})
    assert response.status_code == 200
    assert fetch.call_args.args[0].full_url == ISSUER + "/protocol/openid-connect/certs"
