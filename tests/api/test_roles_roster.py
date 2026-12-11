from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, text

from api.app import age_on, create_app, retirement_date
from api.models import Base, Employee, PublicationState
from api.permissions import PERMISSIONS, ROLES, effective_scope
from api.roster import DEPARTMENTS, monthly_cost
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
        session.add(PublicationState(id=1, version=0))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    app.extensions["jwks"] = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=key.public_key()))

    def token(roles, department=1, **extra):
        claims = {"sub": "actor", "iss": ISSUER, "aud": AUDIENCE,
                  "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                  "realm_access": {"roles": roles}, "department_id": department, **extra}
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    yield app.test_client(), token
    app.extensions["engine"].dispose()


def test_roster_is_consistent():
    sizes = [sum(len(team["members"]) for team in department["teams"]) for department in DEPARTMENTS]
    assert sizes == [12, 20, 17]
    names, full_time = set(), 0
    for department in DEPARTMENTS:
        retiring = 0
        for team in department["teams"]:
            for first, last, birth, title, salary, etp, hired in team["members"]:
                assert (first, last) not in names
                names.add((first, last))
                born, hire = date.fromisoformat(birth), date.fromisoformat(hired)
                assert hire.year - born.year >= 18, (first, last)
                assert Decimal("0.01") <= Decimal(etp) <= 1
                assert 60000 <= salary <= 180000
                retiring += date(2027, 1, 1) <= retirement_date(birth) <= date(2028, 12, 31)
                full_time += etp == "1.00"
        assert retiring >= 2, department["name"]
    assert full_time / len(names) > 0.7
    assert monthly_cost(168000, "1.00") == Decimal("16800.00")
    assert monthly_cost(86000, "0.80") == Decimal("6880.00")


def test_age_and_retirement_rules():
    assert age_on("1962-09-12", date(2026, 9, 11)) == 63
    assert age_on("1962-09-12", date(2026, 9, 12)) == 64
    assert retirement_date("1962-09-12") == date(2027, 10, 1)
    assert retirement_date("1963-12-31") == date(2029, 1, 1)


def test_me_reports_roles_and_effective_permissions(env):
    client, token = env
    data = client.get("/api/v1/me", headers=token(["manager"], preferred_username="m", name="Resp Fin")).get_json()
    assert data["name"] == "Resp Fin" and data["department"] == {"id": 1, "name": "Finance"}
    assert [role["key"] for role in data["roles"]] == ["manager"]
    assert {p["key"]: p["scope"] for p in data["permissions"]} == {
        "projection:read": "department", "scenario:create": "department", "scenario:submit": "department",
        "salary:read": "department"}
    admin = client.get("/api/v1/me", headers=token(["admin", "unknown"], department=None)).get_json()
    assert [role["key"] for role in admin["roles"]] == ["admin"]
    assert [p["key"] for p in admin["permissions"]] == ["identity:simulate"]
    assert client.get("/api/v1/me").status_code == 401


def test_roles_catalog_matches_enforcement(env):
    client, token = env
    data = client.get("/api/v1/roles", headers=token([])).get_json()
    assert {role["key"] for role in data["roles"]} == set(ROLES)
    assert {p["key"] for p in data["permissions"]} == set(PERMISSIONS)
    assert data["rules"]
    # The catalog is what is enforced: probe one endpoint per role and compare with the grants.
    for role in ROLES:
        expect_read = effective_scope([role], "projection:read", 1) is not None
        status = client.get("/api/v1/projections?department_id=1", headers=token([role])).status_code
        assert (status == 200) == expect_read, role
        expect_publish = effective_scope([role], "reconciliation:publish", 1) is not None
        status = client.post("/api/v1/reconciliations", json={"scenario_ids": []}, headers=token([role])).status_code
        assert (status in (200, 201)) == expect_publish, role
        expect_history = effective_scope([role], "reconciliation:read", 1) is not None
        assert (client.get("/api/v1/reconciliations", headers=token([role])).status_code == 200) == expect_history


def test_employee_roster_visibility_and_salary(env):
    client, token = env
    manager = client.get("/api/v1/employees?department_id=1", headers=token(["manager"])).get_json()
    # A manager sees pay within the own department: a scenario preview reveals it anyway.
    assert manager["salary_visible"] is True
    first = manager["teams"][0]["members"][0]
    assert first["matricule"] == "N30-0101" and first["is_manager"] is True
    assert Decimal(first["annual_salary"]) == Decimal("168000") and "monthly_cost" in manager["teams"][0]
    assert sum(team["headcount"] for team in manager["teams"]) == 12
    hr = client.get("/api/v1/employees?department_id=2", headers=token(["hr"])).get_json()
    assert hr["salary_visible"] is True and sum(team["headcount"] for team in hr["teams"]) == 20
    assert Decimal(hr["teams"][0]["members"][0]["monthly_cost"]) == monthly_cost(162000, "1.00")
    assert client.get("/api/v1/employees?department_id=2", headers=token(["manager"])).status_code == 403
    assert client.get("/api/v1/employees?department_id=1", headers=token(["admin"])).status_code == 403
    assert client.get("/api/v1/employees?department_id=9", headers=token(["hr"])).status_code == 404
    assert client.get("/api/v1/employees", headers=token(["hr"])).status_code == 400


def test_employee_roster_is_bounded_searchable_and_aggregated_across_300_people(env):
    client, token = env
    app = client.application
    manager = token(["manager"])
    before = client.get("/api/v1/employees?department_id=1", headers=manager).get_json()
    with app.extensions["db_factory"].begin() as session:
        for index in range(1, 301):
            session.add(Employee(
                department_id=1, team_id=11, matricule=f"SYN-{index:04d}",
                first_name="Synthetic", last_name=f"Person{index:03d}",
                birth_date="1950-06-15" if index % 60 == 0 else "1990-06-15",
                hire_date="2020-01-01", job_title=f"Analyst {index:03d}",
                is_manager=False, etp=Decimal("1.00"), annual_salary=Decimal("120000.00"),
                monthly_cost=Decimal("12000.00"),
            ))

    collected = []
    offsets = []
    offset = 0
    while True:
        page = client.get(
            f"/api/v1/employees?department_id=1&limit=50&offset={offset}", headers=manager
        ).get_json()
        offsets.append(page["pagination"]["offset"])
        collected.extend(member["matricule"] for team in page["teams"] for member in team["members"])
        if page["pagination"]["next_offset"] is None:
            break
        offset = page["pagination"]["next_offset"]
    assert offsets == [0, 50, 100, 150, 200, 250, 300]
    assert len(collected) == len(set(collected)) == 312
    assert collected.count("SYN-0001") == collected.count("SYN-0300") == 1

    searched = client.get(
        "/api/v1/employees?department_id=1&search=person299", headers=manager
    ).get_json()
    assert searched["pagination"]["total"] == 1
    assert searched["teams"][0]["members"][0]["matricule"] == "SYN-0299"
    assert searched["totals"] == {
        "people": before["totals"]["people"] + 300,
        "etp": str(Decimal(before["totals"]["etp"]) + Decimal("300.00")),
        "retiring_people": before["totals"]["retiring_people"] + 5,
        "cost": str(Decimal(before["totals"]["cost"]) + Decimal("3600000.00")),
        "retiring_cost": str(Decimal(before["totals"]["retiring_cost"]) + Decimal("720000.00")),
    }

    retiring = client.get(
        "/api/v1/employees?department_id=1&retiring=1&limit=100", headers=manager
    ).get_json()
    assert retiring["pagination"]["total"] == before["totals"]["retiring_people"] + 5
    retirement_limit = (date.today() + timedelta(days=731)).isoformat()
    assert all(
        member["retirement_date"] <= retirement_limit
        for team in retiring["teams"] for member in team["members"]
    )
    assert client.get(
        "/api/v1/employees?department_id=1&search=%25", headers=manager
    ).get_json()["pagination"]["total"] == 0
    assert client.get(
        "/api/v1/employees?department_id=1&limit=101", headers=manager
    ).status_code == 400
    assert client.get(
        "/api/v1/employees?department_id=1&offset=0&offset=50", headers=manager
    ).status_code == 400


def test_no_team_member_out_earns_the_team_lead():
    leads = ("Responsable", "Directeur", "Directrice", "Trésorier")
    for department in DEPARTMENTS:
        for team in department["teams"]:
            lead_pay = [m[4] for m in team["members"] if m[3].startswith(leads)]
            others = [m[4] for m in team["members"] if not m[3].startswith(leads)]
            assert lead_pay and max(others) < max(lead_pay), (department["name"], team["name"])


def test_targets_expose_identity_but_never_salary(env):
    client, token = env
    data = client.get("/api/v1/targets?department_id=3", headers=token(["hr"])).get_json()
    person = data["employees"][0]
    assert set(person) == {"id", "name", "team_id", "matricule", "job_title", "etp", "age", "retirement_date"}
    assert person["name"] == "Philippe Gindroz"


def test_scenarios_carry_names_and_target_labels(env):
    client, token = env
    body = {"department_id": 1, "name": "Départ", "reason": "Retraite", "kind": "retirement",
            "target_type": "employee", "target_id": 110, "start_date": "2027-06-01", "end_date": "2028-12-31",
            "parameters": {}}
    response = client.post("/api/v1/scenarios", json=body,
                           headers=token(["manager"], name="Resp Finance", preferred_username="manager-finance"))
    scenario = response.get_json()["scenario"]
    assert scenario["department_name"] == "Finance"
    assert scenario["author_name"] == "Resp Finance"
    assert scenario["target_label"] == "Patrick Zbinden (N30-0110)"


def test_migration_0003_keeps_existing_rows():
    engine = create_engine("sqlite://")
    config = Config(str(Path("api") / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0002")
        connection.execute(text("INSERT INTO departments (id, name) VALUES (1, 'Finance')"))
        connection.execute(text("INSERT INTO teams (id, department_id, name) VALUES (11, 1, 'Eq')"))
        connection.execute(text(
            "INSERT INTO employees (id, department_id, team_id, name, is_manager, etp, monthly_cost) "
            "VALUES (101, 1, 11, 'Ancien Nom', 1, 0.50, 3000.00)"))
        command.upgrade(config, "head")
        row = connection.execute(text(
            "SELECT matricule, first_name, annual_salary FROM employees WHERE id = 101")).one()
    assert row[0] == "N30-0101" and row[1] == "Ancien Nom"
    assert Decimal(str(row[2])) == Decimal("60000.00")
    sql = connection_sql(engine)
    assert "monthly_cost >= 0" in sql and "annual_salary >= 0" in sql and "DEFAULT" not in sql
    engine.dispose()


def connection_sql(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT sql FROM sqlite_master WHERE name = 'employees'")).scalar_one()


def test_migration_0003_downgrade_restores_names():
    engine = create_engine("sqlite://")
    config = Config(str(Path("api") / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        connection.execute(text("INSERT INTO departments (id, name) VALUES (1, 'Finance')"))
        connection.execute(text("INSERT INTO teams (id, department_id, name) VALUES (11, 1, 'Eq')"))
        connection.execute(text(
            "INSERT INTO employees (id, department_id, team_id, matricule, first_name, last_name, birth_date, "
            "hire_date, job_title, is_manager, etp, annual_salary, monthly_cost) "
            "VALUES (101, 1, 11, 'N30-0101', 'Claire', 'Dupont', '1980-01-01', '2020-01-01', 'X', 1, 1, 60000, 6000)"))
        command.downgrade(config, "0002")
        assert connection.execute(text("SELECT name FROM employees WHERE id = 101")).scalar_one() == "Claire Dupont"
