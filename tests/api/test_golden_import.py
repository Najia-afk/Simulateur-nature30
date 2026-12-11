from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import func, select

from api.app import create_app
from api.models import AuditEvent, Base, Baseline, Employee, GoldenImportRun, PublicationState
from api.seed import seed

ISSUER = "https://keycloak.example/realms/nature30"
AUDIENCE = "nature30-api"


@pytest.fixture
def env():
    app = create_app({"TESTING": True, "DATABASE_URL": "sqlite://",
                      "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": AUDIENCE})
    Base.metadata.create_all(app.extensions["engine"])
    with app.extensions["db_factory"].begin() as session:
        seed(session, date(2027, 1, 1))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    app.extensions["jwks"] = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=key.public_key())
    )

    def token(roles):
        claims = {
            "sub": "synthetic-operator",
            "iss": ISSUER,
            "aud": AUDIENCE,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            "realm_access": {"roles": roles},
        }
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    yield app, app.test_client(), token
    app.extensions["engine"].dispose()


def roster_rows(count=300):
    rows = []
    teams = [
        ("Finance", "Comptabilité"),
        ("RH", "Recrutement"),
        ("IT", "Infrastructure"),
    ]
    for index in range(1, count + 1):
        department, team = teams[(index - 1) % len(teams)]
        rows.append({
            "matricule": f"SYN-{index:04d}",
            "first_name": f"Camille{index:03d}",
            "last_name": f"Valmont{index:03d}",
            "department": department,
            "team": team,
            "birth_date": "1990-06-15",
            "hire_date": "2020-01-01",
            "job_title": "Analyste financier" if department == "Finance" else "Spécialiste RH",
            "is_manager": False,
            "etp": "1.00",
            "annual_salary": "94000.00",
        })
    return rows


def payload(rows=None, run_id=None):
    return {
        "schema_version": 1,
        "run_id": run_id or str(uuid.uuid4()),
        "source_hash": "a" * 64,
        "employees": rows if rows is not None else roster_rows(),
    }


def test_golden_import_is_hr_only_bounded_audited_and_idempotent(env):
    app, client, token = env
    url = "/api/v1/roster/import"
    assert client.post(url, json=payload()).status_code == 401
    assert client.post(url, json=payload(), headers=token(["manager"])).status_code == 403
    assert client.post(url, json=payload(), headers=token(["admin"])).status_code == 403

    request_payload = payload()
    response = client.post(url, json=request_payload, headers=token(["hr"]))
    assert response.status_code == 201
    assert response.get_json() == {
        "status": "imported",
        "run_id": request_payload["run_id"],
        "imported_count": 300,
        "refreshed_departments": [1, 2, 3],
    }
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Employee)) == 349
        imported = session.scalar(select(Employee).where(Employee.matricule == "SYN-0300"))
        assert imported is not None
        assert imported.department_id == 3
        assert imported.annual_salary == Decimal("94000.00")
        assert imported.monthly_cost == Decimal("9400.00")
        run = session.scalar(select(GoldenImportRun))
        assert session.scalar(select(func.count()).select_from(GoldenImportRun)) == 1
        assert run.source_hash == "a" * 64
        event = session.scalar(select(AuditEvent).where(AuditEvent.action == "roster.import"))
        assert event.actor == "synthetic-operator"
        assert event.target == f"golden-run:{request_payload['run_id']}"
        refreshes = session.scalars(select(AuditEvent).where(AuditEvent.action == "baseline.refresh")).all()
        assert sorted(e.target for e in refreshes) == [
            f"department:{d} golden-run:{request_payload['run_id']}" for d in (1, 2, 3)
        ]

    replay = client.post(url, json=request_payload, headers=token(["hr"]))
    assert replay.status_code == 200
    assert replay.get_json()["status"] == "already_imported"
    changed = payload(roster_rows(), run_id=request_payload["run_id"])
    changed["employees"][0]["annual_salary"] = "95000.00"
    conflict = client.post(url, json=changed, headers=token(["hr"]))
    assert conflict.status_code == 409
    assert client.get(
        "/api/v1/employees?department_id=3&limit=1", headers=token(["hr"])
    ).get_json()["pagination"]["total"] == 117


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["employees"][0].update({"matricule": "N30-0101"}),
        lambda value: value["employees"][0].update({"team": "Not a real team"}),
        lambda value: value["employees"][0].update({"annual_salary": "NaN"}),
        lambda value: value["employees"].append(dict(value["employees"][0])),
    ],
)
def test_invalid_golden_batches_are_rejected_without_partial_writes(env, mutate):
    app, client, token = env
    request_payload = payload(roster_rows(2))
    mutate(request_payload)

    response = client.post(
        "/api/v1/roster/import", json=request_payload, headers=token(["hr"])
    )
    assert response.status_code == 400
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Employee)) == 49
        assert session.scalar(select(func.count()).select_from(GoldenImportRun)) == 0
        assert session.scalar(select(Baseline.amount).where(Baseline.department_id == 1).limit(1)) == Decimal("117040.00")


def test_import_refreshes_baseline_so_preview_and_publication_keep_working(env):
    """Regression: an import must not leave the reference projection behind the roster."""
    app, client, token = env
    with app.extensions["db_factory"].begin() as session:
        session.add(PublicationState(id=1, version=0))
    finance = token(["finance"])
    assert client.post("/api/v1/reconciliations/preview", json={"scenario_ids": []}, headers=finance).status_code == 200

    rows = roster_rows(2)
    rows[0].update(department="RH", team="Recrutement")
    rows[1].update(department="RH", team="Recrutement")
    response = client.post("/api/v1/roster/import", json=payload(rows), headers=token(["hr"]))
    assert response.status_code == 201
    assert response.get_json()["refreshed_departments"] == [2]

    expected = Decimal("182230.00") + 2 * Decimal("9400.00")
    with app.extensions["db_factory"]() as session:
        amounts = session.scalars(select(Baseline.amount).where(Baseline.department_id == 2)).all()
        assert len(amounts) == 24 and set(amounts) == {expected}
        assert session.scalar(select(Baseline.amount).where(Baseline.department_id == 1).limit(1)) == Decimal("117040.00")
    projection = client.get("/api/v1/projections?department_id=2", headers=finance).get_json()
    assert {row["baseline"] for row in projection["months"]} == {str(expected)}
    staff = client.get("/api/v1/employees?department_id=2&limit=1", headers=finance).get_json()
    assert Decimal(staff["totals"]["cost"]) == expected

    preview = client.post("/api/v1/reconciliations/preview", json={"scenario_ids": []}, headers=finance)
    assert preview.status_code == 200
    published = client.post("/api/v1/reconciliations", json={"scenario_ids": []}, headers=finance)
    assert published.status_code == 201
    publication = client.get("/api/v1/projections?department_id=2", headers=finance).get_json()["publication"]
    assert publication["version"] == 1 and publication["baseline_current"] is True

    # A later import moves the reference again: the published figures stay, but are flagged as outdated.
    more = roster_rows(1)
    more[0].update(matricule="SYN-0999", department="RH", team="Recrutement")
    assert client.post("/api/v1/roster/import", json=payload(more), headers=token(["hr"])).status_code == 201
    projection = client.get("/api/v1/projections?department_id=2", headers=finance).get_json()
    assert {row["baseline"] for row in projection["months"]} == {str(expected)}
    assert projection["publication"]["baseline_current"] is False
    untouched = client.get("/api/v1/projections?department_id=1", headers=finance).get_json()
    assert untouched["publication"]["baseline_current"] is True

