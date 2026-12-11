from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event, local
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import delete, event, func, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from api.app import create_app
from api.models import (
    AuditEvent, Baseline, Department, Employee, PublicationState, PublishedProjection, ReconciliationRun, Scenario,
)
from api.seed import seed
from api.roster import DEPARTMENTS, department_cost

ISSUER = "https://keycloak.example/realms/nature30"
FINANCE_COST = department_cost(DEPARTMENTS[0])


@pytest.fixture
def env():
    path = Path(__file__).parent / (".reconciliation-test-" + uuid4().hex + ".sqlite")
    config = {"TESTING": True, "DATABASE_URL": URL.create("sqlite", database=str(path.resolve())).render_as_string(),
              "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": "api"}
    app = create_app(config)
    engine = app.extensions["engine"]
    alembic = Config(str(Path("api") / "alembic.ini"))
    with engine.begin() as connection:
        alembic.attributes["connection"] = connection
        command.upgrade(alembic, "head")
    with app.extensions["db_factory"].begin() as session:
        seed(session, date(2026, 1, 1))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    app.extensions["jwks"] = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=key.public_key()))

    def token(roles, subject="actor", department=1):
        claims = {"sub": subject, "iss": ISSUER, "aud": "api",
                  "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                  "realm_access": {"roles": roles}, "department_id": department}
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    yield app, app.test_client(), token, config
    engine.dispose()
    path.unlink(missing_ok=True)


def draft(**changes):
    value = {"department_id": 1, "name": "Fictif", "reason": "Fictif",
             "kind": "recruitment", "target_type": "team", "target_id": 11,
             "start_date": "2026-01-01", "end_date": "2026-02-28",
             "parameters": {"monthly_salary": "3100", "etp": "1"}}
    value.update(changes)
    return value


def approved(client, token, **changes):
    payload = draft(**changes)
    manager = token(["manager"], subject="manager", department=payload["department_id"])
    finance = token(["finance"], subject="finance")
    created = client.post("/api/v1/scenarios", headers=manager, json=payload)
    assert created.status_code == 201, created.get_json()
    scenario_id = created.get_json()["scenario"]["id"]
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=manager).status_code == 200
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision", headers=finance,
                       json={"decision": "approve", "reason": ""}).status_code == 200
    return scenario_id


def reconcile(client, headers, ids):
    return client.post("/api/v1/reconciliations", headers=headers, json={"scenario_ids": ids})


def test_publishing_without_initialised_state_is_a_client_error(env):
    app, client, token, _config = env
    with app.extensions["db_factory"].begin() as session:
        session.execute(delete(PublicationState))
    response = reconcile(client, token(["finance"]), [])
    assert response.status_code == 409
    assert "publication state unavailable" in response.get_json()["error"]
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 0


def test_published_comparison_replay_and_restart(env):
    app, client, token, config = env
    finance = token(["finance"], subject="finance")
    first = reconcile(client, finance, [])
    assert first.status_code == 201
    first_run = first.get_json()["reconciliation"]
    assert first_run["version"] == 1
    base = client.get("/api/v1/projections?department_id=1", headers=finance).get_json()
    assert Decimal(base["months"][0]["delta"]) == 0
    first_id = approved(client, token)
    second_id = approved(client, token, kind="external_service", parameters={"monthly_cost": "1000"})
    second = reconcile(client, finance, [second_id, first_id]).get_json()["reconciliation"]
    assert second["version"] == 2
    assert second["scenario_ids"] == [first_id, second_id]
    comparison = client.get("/api/v1/projections?department_id=1", headers=token(["manager"])).get_json()
    month = comparison["months"][0]
    assert comparison["publication"]["id"] == second["id"]
    assert Decimal(month["baseline"]) == FINANCE_COST
    assert Decimal(month["scenario"]) == FINANCE_COST + Decimal("4720.00")
    assert Decimal(month["delta"]) == Decimal("4720.00")
    assert Decimal(month["delta_nature30"]) == Decimal("3720.00")
    assert Decimal(month["delta_external"]) == Decimal("1000.00")
    assert client.get("/api/v1/projections?department_id=2",
                      headers=token(["manager"])).status_code == 403
    previous = client.get(f"/api/v1/projections?department_id=1&run_id={first_run['id']}",
                          headers=finance).get_json()
    assert Decimal(previous["months"][0]["delta"]) == 0
    response = reconcile(client, finance, [first_id, second_id])
    repeat = response.get_json()["reconciliation"]
    assert response.status_code == 200
    assert repeat["version"] == 2 and repeat["id"] == second["id"] and repeat["replayed"]
    assert repeat["input_hash"] == second["input_hash"]
    with app.extensions["db_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 2
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "reconciliation.replay")) == 1
    detail = client.get(f"/api/v1/reconciliations/{second['id']}", headers=finance).get_json()["reconciliation"]
    assert detail["scenario_ids"] == [first_id, second_id]
    assert [(d["scenario_id"], d["decided_by"]) for d in detail["decisions"]] == [
        (first_id, "finance"), (second_id, "finance")]
    assert client.get(f"/api/v1/reconciliations/{second['id']}",
                      headers=token(["manager"])).status_code == 403
    assert client.get("/api/v1/reconciliations", headers=token(["manager"])).status_code == 403
    history = client.get("/api/v1/reconciliations?limit=1", headers=token(["hr"])).get_json()
    assert history["reconciliations"][0]["id"] == second["id"] and history["next_offset"] == 1
    with app.extensions["db_factory"].begin() as session:
        session.scalar(select(Baseline).where(Baseline.department_id == 1,
                                              Baseline.month == "2026-01")).amount = Decimal("1.00")
        session.get(Department, 1).name = "Nouveau nom"
    assert Decimal(client.get("/api/v1/projections?department_id=1", headers=finance).get_json()[
        "months"][0]["baseline"]) == FINANCE_COST
    app.extensions["engine"].dispose()
    restarted = create_app(config)
    restarted.extensions["jwks"] = app.extensions["jwks"]
    with restarted.test_client() as restarted_client:
        data = restarted_client.get("/api/v1/projections?department_id=1", headers=finance).get_json()
        assert data["publication"]["version"] == 2
        assert data["department"]["name"] == "Finance"
        assert Decimal(data["months"][0]["delta"]) == Decimal("4720.00")
    restarted.extensions["engine"].dispose()


def test_composed_preview_is_read_only_and_matches_publication(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    first_id = approved(client, token)
    second_id = approved(
        client, token, department_id=2, target_id=21, kind="external_service",
        parameters={"monthly_cost": "1000"},
    )
    response = client.post("/api/v1/reconciliations/preview", headers=finance,
                           json={"scenario_ids": [first_id, second_id]})
    assert response.status_code == 200
    body = response.get_json()
    assert body["scenario_ids"] == [first_id, second_id]
    assert [item["id"] for item in body["scenarios"]] == [first_id, second_id]
    assert body["scenarios"][0]["department_name"] == "Finance"
    assert len(body["projections"]) == 3
    finance_projection = body["projections"][0]
    rh_projection = body["projections"][1]
    assert finance_projection["department"] == {"id": 1, "name": "Finance"}
    assert rh_projection["department"] == {"id": 2, "name": "RH"}
    assert finance_projection["months"][0]["delta_nature30"] == "3720.00"
    assert finance_projection["months"][0]["delta_external"] == "0.00"
    assert rh_projection["months"][0]["delta_nature30"] == "0.00"
    assert rh_projection["months"][0]["delta_external"] == "1000.00"

    baseline = client.post("/api/v1/reconciliations/preview", headers=finance,
                           json={"scenario_ids": []})
    assert baseline.status_code == 200
    assert all(
        all(month["delta"] == "0.00" for month in projection["months"])
        for projection in baseline.get_json()["projections"]
    )
    with app.extensions["db_factory"]() as session:
        state = session.get(PublicationState, 1)
        assert state.version == 0 and state.run_id is None
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 0
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action.like("reconciliation.%"))) == 0

    assert client.post("/api/v1/reconciliations/preview", headers=token(["manager"]),
                       json={"scenario_ids": [first_id]}).status_code == 403
    assert client.post("/api/v1/reconciliations/preview", headers=finance,
                       json={"scenario_ids": [first_id, first_id]}).status_code == 400

    assert reconcile(client, finance, [first_id, second_id]).status_code == 201
    for projection in body["projections"]:
        department_id = projection["department"]["id"]
        published = client.get(
            f"/api/v1/projections?department_id={department_id}", headers=finance
        ).get_json()
        assert projection["months"] == published["months"]


def test_permissions_and_validation_do_not_publish(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    assert reconcile(client, {}, []).status_code == 401
    assert reconcile(client, token(["manager"]), []).status_code == 403
    assert reconcile(client, token(["hr"]), []).status_code == 403
    for ids in ([1, 1], [True], [-1], ["1"], list(range(1, 102))):
        assert reconcile(client, finance, ids).status_code == 400
    manager = token(["manager"])
    scenario_id = client.post("/api/v1/scenarios", headers=manager, json=draft()).get_json()["scenario"]["id"]
    assert reconcile(client, finance, [scenario_id]).status_code == 409
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=manager).status_code == 200
    assert reconcile(client, finance, [scenario_id]).status_code == 409
    assert client.post(f"/api/v1/scenarios/{scenario_id}/decision", headers=finance,
                       json={"decision": "reject", "reason": "Non"}).status_code == 200
    assert reconcile(client, finance, [scenario_id]).status_code == 409
    assert reconcile(client, finance, [999]).status_code == 409
    with app.extensions["db_factory"]() as session:
        state = session.get(PublicationState, 1)
        assert state.version == 0 and state.run_id is None
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 0


def test_conflicts_include_team_members_and_disjoint_days_same_month(env):
    _, client, token, _ = env
    finance = token(["finance"], subject="finance")
    initial = reconcile(client, finance, []).get_json()["reconciliation"]
    a = approved(client, token, kind="salary_adjustment", target_type="team", target_id=11,
                 start_date="2026-01-01", end_date="2026-01-15", parameters={"percent": "10"})
    b = approved(client, token, kind="activity_change", target_type="employee", target_id=101,
                 start_date="2026-01-16", end_date="2026-01-31", parameters={"etp": "0.5"})
    response = reconcile(client, finance, [a, b])
    assert response.status_code == 409
    assert response.get_json()["conflicts"] == [
        {"scenario_ids": [a, b], "code": "overlapping_person_month"}]
    preview = client.post("/api/v1/reconciliations/preview", headers=finance,
                          json={"scenario_ids": [a, b]})
    assert preview.status_code == 409
    assert preview.get_json()["conflicts"] == response.get_json()["conflicts"]
    assert client.get("/api/v1/projections?department_id=1", headers=finance).get_json()[
        "publication"]["id"] == initial["id"]
    c = approved(client, token, kind="activity_change", target_type="employee", target_id=101,
                 start_date="2026-02-01", end_date="2026-02-28", parameters={"etp": "0.5"})
    assert reconcile(client, finance, [a, c]).status_code == 201
    combined = client.get("/api/v1/projections?department_id=1", headers=finance).get_json()["months"]
    a_preview = client.get(f"/api/v1/projections?department_id=1&scenario_id={a}",
                           headers=finance).get_json()["months"]
    c_preview = client.get(f"/api/v1/projections?department_id=1&scenario_id={c}",
                           headers=finance).get_json()["months"]
    for i in range(24):
        assert Decimal(combined[i]["delta"]) == Decimal(a_preview[i]["delta"]) + Decimal(c_preview[i]["delta"])


@pytest.mark.parametrize("stale", ["changed", "missing"])
def test_stale_scenario_cannot_be_approved_but_can_be_rejected(env, stale):
    app, client, token, _ = env
    manager = token(["manager"], subject="manager")
    finance = token(["finance"], subject="finance")
    scenario_id = client.post("/api/v1/scenarios", headers=manager, json=draft()).get_json()["scenario"]["id"]
    assert client.post(f"/api/v1/scenarios/{scenario_id}/submit", headers=manager).status_code == 200
    with app.extensions["db_factory"].begin() as session:
        if stale == "changed":
            session.get(Employee, 101).monthly_cost += Decimal("1.00")
        else:
            session.get(Scenario, scenario_id).source_hash = None
    preview = client.get(f"/api/v1/projections?department_id=1&scenario_id={scenario_id}", headers=finance)
    assert preview.status_code == 409
    decision = f"/api/v1/scenarios/{scenario_id}/decision"
    assert client.post(decision, headers=finance, json={"decision": "approve", "reason": ""}).status_code == 409
    assert client.post(decision, headers=finance, json={"decision": "reject", "reason": "À refaire"}).status_code == 200


def test_stale_scenario_and_invalid_baseline_fail_closed(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    scenario_id = approved(client, token, kind="activity_change", target_type="employee",
                           target_id=101, parameters={"etp": "0.5"})
    with app.extensions["db_factory"].begin() as session:
        session.get(Employee, 101).monthly_cost += Decimal("1.00")
    preview = client.get(f"/api/v1/projections?department_id=1&scenario_id={scenario_id}", headers=finance)
    assert preview.status_code == 409
    assert reconcile(client, finance, [scenario_id]).status_code == 409
    with app.extensions["db_factory"].begin() as session:
        row = session.scalar(select(Baseline).where(Baseline.department_id == 1))
        session.delete(row)
    assert reconcile(client, finance, []).status_code == 409
    with app.extensions["db_factory"]() as session:
        assert session.get(PublicationState, 1).version == 0


def test_changed_sources_and_legacy_scenarios_are_not_published(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    scenario_id = approved(client, token, kind="salary_adjustment", target_type="team",
                           target_id=11, parameters={"percent": "0"})
    with app.extensions["db_factory"].begin() as session:
        session.get(Employee, 101).team_id = 12
    assert reconcile(client, finance, [scenario_id]).status_code == 409
    with app.extensions["db_factory"].begin() as session:
        session.get(Employee, 101).team_id = 11
        session.get(Scenario, scenario_id).source_hash = None
    assert reconcile(client, finance, [scenario_id]).status_code == 409


def test_inconsistent_baseline_or_organization_is_rejected(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    first = reconcile(client, finance, []).get_json()["reconciliation"]
    with app.extensions["db_factory"].begin() as session:
        row = session.scalar(select(Baseline).where(
            Baseline.department_id == 1, Baseline.month == "2026-01"))
        row.amount += Decimal("1.00")
    assert reconcile(client, finance, []).status_code == 409
    with app.extensions["db_factory"].begin() as session:
        row = session.scalar(select(Baseline).where(
            Baseline.department_id == 1, Baseline.month == "2026-01"))
        row.amount -= Decimal("1.00")
        session.get(Employee, 101).team_id = 21
    assert reconcile(client, finance, []).status_code == 409
    with app.extensions["db_factory"]() as session:
        state = session.get(PublicationState, 1)
        assert state.version == 1 and state.run_id == first["id"]


def test_audit_failure_rolls_back_results_and_pointer(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    previous = reconcile(client, finance, []).get_json()["reconciliation"]
    scenario_id = approved(client, token)

    def fail_audit(session, _context, _instances):
        if any(isinstance(item, AuditEvent) and item.action == "reconciliation.publish"
               for item in session.new):
            raise RuntimeError("sensitive audit failure")
    event.listen(Session, "before_flush", fail_audit)
    try:
        response = reconcile(client, finance, [scenario_id])
    finally:
        event.remove(Session, "before_flush", fail_audit)
    assert response.status_code == 500
    assert response.get_json() == {"error": "internal error"}
    with app.extensions["db_factory"]() as session:
        state = session.get(PublicationState, 1)
        assert state.version == 1 and state.run_id == previous["id"]
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 1
        assert session.scalar(select(func.count()).select_from(PublishedProjection)) == 72
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "reconciliation.publish")) == 1


def test_replay_detects_damaged_snapshot(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    first = reconcile(client, finance, []).get_json()["reconciliation"]
    with app.extensions["db_factory"].begin() as session:
        row = session.scalar(select(PublishedProjection).where(
            PublishedProjection.run_id == first["id"], PublishedProjection.department_id == 1))
        row.baseline += Decimal("1.00")
    response = reconcile(client, finance, [])
    assert response.status_code == 409
    assert response.get_json()["error"] == "published snapshot integrity failure"
    with app.extensions["db_factory"]() as session:
        assert session.get(PublicationState, 1).version == 1
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 1


def test_concurrent_publications_are_serialized(env):
    app, client, token, _ = env
    finance = token(["finance"], subject="finance")
    scenario_id = approved(client, token)
    locked, release, second_at_lock = Event(), Event(), Event()
    thread_state = local()

    def pause_first(session, _context, _instances):
        if not locked.is_set() and any(
                isinstance(item, AuditEvent) and item.action == "reconciliation.publish"
                for item in session.new):
            locked.set()
            if not release.wait(5):
                raise RuntimeError("test timed out")

    def request(second=False):
        thread_state.second = second
        with app.test_client() as client:
            return reconcile(client, finance, [scenario_id] if second else [])

    def observe_lock(_connection, _cursor, statement, _parameters, _context, _many):
        if getattr(thread_state, "second", False) and statement.startswith("UPDATE publication_state"):
            second_at_lock.set()

    event.listen(Session, "before_flush", pause_first)
    event.listen(app.extensions["engine"], "before_cursor_execute", observe_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(request)
            assert locked.wait(5)
            second = pool.submit(request, True)
            assert second_at_lock.wait(5)
            assert not second.done()
            release.set()
            responses = [first.result(timeout=10), second.result(timeout=10)]
    finally:
        release.set()
        event.remove(Session, "before_flush", pause_first)
        event.remove(app.extensions["engine"], "before_cursor_execute", observe_lock)
    assert [r.status_code for r in responses] == [201, 201]
    assert {r.get_json()["reconciliation"]["version"] for r in responses} == {1, 2}
    with app.extensions["db_factory"]() as session:
        assert session.get(PublicationState, 1).version == 2
        assert session.scalar(select(func.count()).select_from(ReconciliationRun)) == 2


def test_upgrade_preserves_existing_scenarios():
    app = create_app({"TESTING": True, "DATABASE_URL": "sqlite://",
                      "OIDC_ISSUER": ISSUER, "OIDC_AUDIENCE": "api"})
    engine = app.extensions["engine"]
    config = Config(str(Path("api") / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0001")
        for dept in (1, 2, 3):
            connection.exec_driver_sql("INSERT INTO departments (id, name) VALUES (?, ?)", (dept, f"D{dept}"))
            connection.exec_driver_sql("INSERT INTO teams (id, department_id, name) VALUES (?, ?, ?)",
                                       (dept * 10 + 1, dept, "Equipe"))
            connection.exec_driver_sql(
                "INSERT INTO employees (id, department_id, team_id, name, is_manager, etp, monthly_cost) "
                "VALUES (?, ?, ?, 'Ancien', 1, 1, 5000)", (dept * 100 + 1, dept, dept * 10 + 1))
            for offset in range(24):
                connection.exec_driver_sql(
                    "INSERT INTO baseline (department_id, month, amount) VALUES (?, ?, 5000)",
                    (dept, f"{2026 + offset // 12}-{offset % 12 + 1:02}"))
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO scenarios (id,department_id,name,reason,kind,start_date,end_date,"
            "target_type,target_id,parameters,impacts,status,author,created_at) "
            "VALUES (1,1,'legacy','fictif','retirement','2026-01-01','2027-12-31',"
            "'employee',101,'{}','{}','draft','author','2026-01-01 00:00:00')")
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    with app.extensions["db_factory"]() as session:
        assert session.get(Scenario, 1).source_hash is None
        assert session.get(PublicationState, 1).version == 0
        assert session.scalar(select(func.count()).select_from(Baseline)) == 72
    engine.dispose()
