"""Front pages and demo account switching, with the identity API mocked."""
import re
import time

import pytest

from nature30 import api, create_app, personas

KEY = "environment-secret-12345678901234567890"


def identity(*keys, roles=(("admin", "Administrateur de la démo"),), subject="admin-1"):
    return {"subject": subject, "username": "u", "name": "Utilisateur",
            "roles": [{"key": k, "label": label} for k, label in roles], "department": None,
            "permissions": [{"key": k, "label": k, "scope": "all", "scope_label": "tous"} for k in keys]}


@pytest.fixture
def make_app(store, monkeypatch):
    def build(demo):
        for name in ("DEMO_PASSWORD_FINANCE", "DEMO_PASSWORD_HR", "DEMO_PASSWORD_MANAGER"):
            monkeypatch.setenv(name, "demo-pass")
        monkeypatch.setenv("WEB_SECRET_KEY", KEY)
        if demo:
            monkeypatch.setenv("DEMO_MODE", "true")
            monkeypatch.setenv("DEMO_CLIENT_SECRET", "client-secret")
        else:
            monkeypatch.delenv("DEMO_MODE", raising=False)
        return create_app({"TESTING": True, "OIDC_ISSUER": "https://iam.example/realms/nature",
                           "OIDC_CLIENT_ID": "web", "OIDC_REDIRECT_URI": "https://web.example/auth/callback",
                           "API_BASE_URL": "https://api.example",
                           "SESSION_DB_PATH": str(store / "sessions.sqlite")})
    return build


def login_as(client, token):
    with client.session_transaction(base_url="https://web.example") as stored:
        stored["access_token"] = token
        stored["expires_at"] = time.time() + 300


def csrf_from(page):
    return re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()


POST = {"base_url": "https://web.example", "headers": {"Referer": "https://web.example/roles"}}


@pytest.fixture
def switching(monkeypatch):
    """Identity depends on the token: the admin holds identity:simulate, the persona does not."""
    holders = {"admin-token": identity("identity:simulate"),
               "persona-token": identity("projection:read", roles=(("manager", "Responsable"),), subject="p-1")}
    monkeypatch.setattr(api, "me", lambda token=None: holders[token or "admin-token"]
                        if token else holders[current["token"]])
    current = {"token": "admin-token"}
    monkeypatch.setattr("nature30.routes.persona_token",
                        lambda username: {"access_token": "persona-token", "expires_at": time.time() + 300})
    monkeypatch.setattr(api, "roles_catalog", lambda: {"roles": [], "permissions": [], "rules": []})
    current["events"] = []

    def record(method, path, params=None, payload=None, token=None):
        assert (method, path) == ("POST", "/api/v1/identity/simulations")
        current["events"].append((payload["action"], payload["persona"], token))
        return {"status": "recorded"}
    monkeypatch.setattr(api, "call", record)
    return current


def test_admin_switches_account_and_returns(make_app, switching):
    app = make_app(demo=True)
    client = app.test_client()
    login_as(client, "admin-token")
    page = client.get("/roles", base_url="https://web.example")
    assert b"Voir en tant que" in page.data
    switching["token"] = "persona-token"
    result = client.post("/demo/switch", data={"csrf_token": csrf_from(page), "persona": "manager-finance"}, **POST)
    assert result.status_code == 302
    with client.session_transaction(base_url="https://web.example") as stored:
        assert stored["access_token"] == "persona-token" and stored["persona"] == "manager-finance"
        assert stored["origin"]["access_token"] == "admin-token"
    banner = client.get("/roles", base_url="https://web.example")
    assert b"Mode d\xc3\xa9mo" in banner.data and b"Isabelle Rochat" in banner.data
    switching["token"] = "admin-token"
    back = client.post("/demo/reset", data={"csrf_token": csrf_from(banner)}, **POST)
    assert back.status_code == 302
    with client.session_transaction(base_url="https://web.example") as stored:
        assert stored["access_token"] == "admin-token" and "origin" not in stored and "persona" not in stored
    # Both transitions are audited by the API under the administrator's own token.
    assert switching["events"] == [("start", "manager-finance", "admin-token"), ("end", "manager-finance", "admin-token")]


def test_switch_is_cancelled_when_it_cannot_be_audited(make_app, switching, monkeypatch):
    client = make_app(demo=True).test_client()
    login_as(client, "admin-token")
    page = client.get("/roles", base_url="https://web.example")
    closed = []
    monkeypatch.setattr("nature30.routes.end_persona_session", closed.append)

    def failing(method, path, params=None, payload=None, token=None):
        raise api.APIError(502, "down")
    monkeypatch.setattr(api, "call", failing)
    result = client.post("/demo/switch", data={"csrf_token": csrf_from(page), "persona": "finance"}, **POST)
    assert result.status_code == 502
    with client.session_transaction(base_url="https://web.example") as stored:
        assert stored["access_token"] == "admin-token" and "persona" not in stored


def test_switch_is_refused_without_the_permission(make_app, switching, monkeypatch):
    app = make_app(demo=True)
    monkeypatch.setattr(api, "me", lambda token=None: identity("projection:read", roles=(("manager", "Responsable"),)))
    client = app.test_client()
    login_as(client, "manager-token")
    page = client.get("/roles", base_url="https://web.example")
    assert b"Voir en tant que" not in page.data
    result = client.post("/demo/switch", data={"csrf_token": csrf_from(page), "persona": "finance"}, **POST)
    assert result.status_code == 403
    with client.session_transaction(base_url="https://web.example") as stored:
        assert stored["access_token"] == "manager-token" and "origin" not in stored


def test_switch_is_unavailable_when_demo_mode_is_off(make_app, switching):
    client = make_app(demo=False).test_client()
    login_as(client, "admin-token")
    page = client.get("/roles", base_url="https://web.example")
    assert b"Voir en tant que" not in page.data
    assert client.post("/demo/switch", data={"csrf_token": csrf_from(page), "persona": "finance"}, **POST).status_code == 404


def test_unknown_persona_is_rejected(make_app, switching):
    client = make_app(demo=True).test_client()
    login_as(client, "admin-token")
    page = client.get("/roles", base_url="https://web.example")
    assert client.post("/demo/switch", data={"csrf_token": csrf_from(page), "persona": "root"}, **POST).status_code == 400


def test_expired_persona_falls_back_to_the_administrator(make_app, switching):
    client = make_app(demo=True).test_client()
    with client.session_transaction(base_url="https://web.example") as stored:
        stored.update(access_token="persona-token", expires_at=time.time() - 1, persona="finance",
                      origin={"access_token": "admin-token", "expires_at": time.time() + 300})
    result = client.get("/roles", base_url="https://web.example")
    assert result.status_code == 302
    with client.session_transaction(base_url="https://web.example") as stored:
        assert stored["access_token"] == "admin-token"


def test_demo_mode_requires_a_client_secret(make_app, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("WEB_SECRET_KEY", KEY)
    monkeypatch.delenv("DEMO_CLIENT_SECRET", raising=False)
    with pytest.raises(ValueError, match="DEMO_CLIENT_SECRET"):
        create_app({"TESTING": True, "OIDC_ISSUER": "https://iam.example/realms/n", "OIDC_CLIENT_ID": "w",
                    "OIDC_REDIRECT_URI": "https://web.example/auth/callback", "API_BASE_URL": "https://api.example",
                    "SESSION_DB_PATH": "/tmp/unused.sqlite"})


def test_menu_and_guards_follow_permissions(make_app, monkeypatch):
    client = make_app(demo=False).test_client()
    monkeypatch.setattr(api, "me", lambda token=None: identity(
        "projection:read", roles=(("manager", "Responsable de département"),)))
    monkeypatch.setattr(api, "departments", lambda: [])
    login_as(client, "t")
    home = client.get("/", base_url="https://web.example")
    assert b'href="/reconciliations"' not in home.data and b'href="/effectifs"' in home.data
    refused = client.get("/reconciliations", base_url="https://web.example")
    assert refused.status_code == 403 and "Responsable de département".encode() in refused.data
    monkeypatch.setattr(api, "me", lambda token=None: identity(roles=(("admin", "Administrateur"),)))
    assert client.get("/", base_url="https://web.example").location.endswith("/roles")


def test_personas_only_listed_when_password_is_configured(monkeypatch):
    for name in ("DEMO_PASSWORD_FINANCE", "DEMO_PASSWORD_HR", "DEMO_PASSWORD_MANAGER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEMO_MODE", "true")
    assert personas.available() == []
    monkeypatch.setenv("DEMO_PASSWORD_HR", "x")
    assert [p["username"] for p in personas.available()] == ["hr"]
    monkeypatch.setenv("DEMO_MODE", "false")
    assert personas.available() == [] and personas.password("hr") is None


def test_leaving_a_persona_closes_its_keycloak_session(make_app, switching, monkeypatch):
    closed = []
    monkeypatch.setattr("nature30.routes.end_persona_session", closed.append)
    client = make_app(demo=True).test_client()
    with client.session_transaction(base_url="https://web.example") as stored:
        stored.update(access_token="persona-token", expires_at=time.time() + 300, persona="finance",
                      persona_refresh="refresh-1",
                      origin={"access_token": "admin-token", "expires_at": time.time() + 300})
    page = client.get("/roles", base_url="https://web.example")
    client.post("/demo/reset", data={"csrf_token": csrf_from(page)}, **POST)
    assert closed == ["refresh-1"]


STAFF = {
    "department": {"id": 1, "name": "Finance"}, "charges_coefficient": "1.20", "salary_visible": True,
    "totals": {"people": 2, "etp": "2.00", "cost": "20000.00",
               "retiring_people": 1, "retiring_cost": "96000.00"},
    "pagination": {"limit": 50, "offset": 0, "total": 2,
                   "next_offset": None, "previous_offset": None},
    "filters": {"search": "", "retiring": False},
    "teams": [{"id": 11, "name": "Comptabilité", "headcount": 2, "etp": "2.00", "monthly_cost": "20000.00",
               "members": [
                   {"id": 101, "matricule": "N30-0101", "first_name": "Isabelle", "last_name": "Rochat",
                    "job_title": "Directrice", "is_manager": True, "etp": "1.00", "age": 58, "hire_date": "2008-03-01",
                    "retirement_date": "2999-01-01", "retiring": False,
                    "annual_salary": "120000.00", "monthly_cost": "12000.00"},
                   {"id": 102, "matricule": "N30-0102", "first_name": "Marc", "last_name": "Berthoud",
                    "job_title": "Comptable senior", "is_manager": False, "etp": "1.00", "age": 64,
                    "hire_date": "1996-08-01", "retirement_date": "2000-01-01",
                    "retiring": True,
                    "annual_salary": "80000.00", "monthly_cost": "8000.00"}]}],
}


def test_staff_page_shows_pay_retirement_exposure_and_creation_link(make_app, monkeypatch):
    client = make_app(demo=False).test_client()
    monkeypatch.setattr(api, "me", lambda token=None: identity(
        "projection:read", "scenario:create", "salary:read", roles=(("manager", "Responsable"),)))
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    monkeypatch.setattr(api, "employees", lambda department_id, **kwargs: STAFF)
    login_as(client, "t")
    page = client.get("/effectifs", base_url="https://web.example").get_data(as_text=True)
    assert "N30-0102" in page and "CHF\u00a096\u2019000" in page          # 8 000 x 12 retiring cost, whole francs
    assert "1 départ à la retraite" in page and "janv. 2000" in page
    assert "Créer le scénario" in page and "kind=retirement" in page
    assert "employee%3A102" in page or "employee:102" in page
    assert "Rechercher une personne" in page and 'name="search"' in page
    assert 'aria-label="Pagination des effectifs"' in page


def test_staff_page_hides_pay_when_not_granted(make_app, monkeypatch):
    client = make_app(demo=False).test_client()
    monkeypatch.setattr(api, "me", lambda token=None: identity("projection:read", roles=(("x", "Lecteur"),)))
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    hidden = {**STAFF, "salary_visible": False,
              "totals": {key: value for key, value in STAFF["totals"].items()
                         if key not in ("cost", "retiring_cost")},
              "teams": [{**STAFF["teams"][0], "members": [
                  {k: v for k, v in m.items() if k not in ("annual_salary", "monthly_cost")}
                  for m in STAFF["teams"][0]["members"]]}]}
    hidden["teams"][0].pop("monthly_cost", None)
    monkeypatch.setattr(api, "employees", lambda department_id, **kwargs: hidden)
    login_as(client, "t")
    page = client.get("/effectifs", base_url="https://web.example").get_data(as_text=True)
    assert "Salaires masqués" in page and "120\u00a0000.00" not in page and "Créer le scénario" not in page


def test_staff_server_filters_and_pagination_preserve_state(make_app, monkeypatch):
    client = make_app(demo=False).test_client()
    monkeypatch.setattr(api, "me", lambda token=None: identity("projection:read"))
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    requested = []
    data = {
        **STAFF,
        "filters": {"search": "Marc", "retiring": True},
        "pagination": {"limit": 25, "offset": 25, "total": 100,
                       "next_offset": 50, "previous_offset": 0},
    }

    def employees(department_id, **kwargs):
        requested.append((department_id, kwargs))
        return data

    monkeypatch.setattr(api, "employees", employees)
    login_as(client, "t")
    response = client.get(
        "/effectifs?department_id=1&search=+Marc+&retiring=1&offset=25&limit=25",
        base_url="https://web.example",
    )
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert requested == [("1", {"search": "Marc", "retiring": True, "offset": 25, "limit": 25})]
    assert "26–50 sur 100" in page
    assert "search=Marc" in page and "retiring=1" in page and "offset=50" in page and "limit=25" in page


def test_new_scenario_form_is_prefilled_from_the_retirement_link(make_app, monkeypatch):
    client = make_app(demo=False).test_client()
    monkeypatch.setattr(api, "me", lambda token=None: identity("projection:read", "scenario:create"))
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    monkeypatch.setattr(api, "targets", lambda department_id: {
        "teams": [], "employees": [{"id": 102, "name": "Marc Berthoud", "team_id": 11, "job_title": "Comptable",
                                    "matricule": "N30-0102", "age": 64}],
        "horizon": {"start": "2027-01-01", "end": "2028-12-31"}})
    login_as(client, "t")
    page = client.get("/scenarios/new?department_id=1&kind=retirement&target=employee:102&start_date=2027-10-01"
                      "&name=Départ", base_url="https://web.example").get_data(as_text=True)
    assert 'value="employee:102" selected' in page and 'value="2027-10-01"' in page and 'value="Départ"' in page
    assert 'value="retirement" selected' in page


def test_publication_history_lists_scenario_names(make_app, monkeypatch):
    client = make_app(demo=False).test_client()
    monkeypatch.setattr(api, "me", lambda token=None: identity("reconciliation:read"))
    monkeypatch.setattr(api, "publications", lambda: [
        {"id": 2, "version": 2, "created_at": "2027-02-01T10:30:00+00:00", "scenario_ids": [7]},
        {"id": 1, "version": 1, "created_at": "2027-01-01T09:00:00+00:00", "scenario_ids": []}])
    monkeypatch.setattr(api, "scenarios", lambda offset: ([{"id": 7, "name": "Renfort comptable"}], None))
    login_as(client, "t")
    page = client.get("/publications", base_url="https://web.example").get_data(as_text=True)
    assert "Renfort comptable" in page and "En vigueur" in page and "Base seule" in page
    assert "n° 7" in page  # the scenario number stays visible next to its name for traceability


def test_dashboard_splits_personnel_cost_into_salaries_and_charges():
    from decimal import Decimal
    from nature30.routes import projection_summary
    row = {"month": "2027-01", "baseline": Decimal("12000"), "scenario": Decimal("12000"), "delta": Decimal("0"),
           "baseline_nature30": Decimal("12000"), "baseline_external": Decimal("0"),
           "delta_nature30": Decimal("0"), "delta_external": Decimal("0")}
    summary = projection_summary({"months": [row], "charges_coefficient": "1.20"})
    assert summary["salaries"] == Decimal("10000.00") and summary["social_charges"] == Decimal("2000.00")

