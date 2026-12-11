import base64
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import requests
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web"))

from nature30 import create_app


@pytest.fixture
def app(store):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-key-not-used-in-production-123456789",
        "OIDC_ISSUER": "https://iam.example/realms/nature",
        "OIDC_CLIENT_ID": "nature-web",
        "OIDC_CLIENT_SECRET": "test-client-secret",
        "OIDC_REDIRECT_URI": "https://web.example/auth/callback",
        "API_BASE_URL": "https://api.example",
        "SESSION_DB_PATH": str(store / "sessions.sqlite"),
    })


def csrf(client):
    response = client.get("/login", base_url="https://web.example")
    return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()


def login_start(client):
    token = csrf(client)
    return client.post("/login", data={"csrf_token": token}, base_url="https://web.example", headers={"Referer": "https://web.example/login"})


@pytest.fixture
def oidc(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update({"kid": "key-1", "use": "sig", "alg": "RS256"})
    state = {"nonce": None, "challenge": None, "claims": {}, "exchange": None, "bad_signature": False}
    issuer = "https://iam.example/realms/nature"

    def send(self, req, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response.url = req.url
        response.request = req
        response.headers["Content-Type"] = "application/json"
        if req.url == issuer + "/.well-known/openid-configuration":
            content = {
                "issuer": issuer, "authorization_endpoint": issuer + "/auth",
                "token_endpoint": issuer + "/token", "jwks_uri": issuer + "/keys",
                "id_token_signing_alg_values_supported": ["RS256"],
                "code_challenge_methods_supported": ["S256"],
            }
        elif req.url == issuer + "/keys":
            content = {"keys": [public]}
        elif req.url == issuer + "/token":
            state["exchange"] = req
            body = parse_qs(req.body)
            verifier = body["code_verifier"][0]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            assert challenge == state["challenge"]
            claims = {"iss": issuer, "sub": "user-1", "aud": "nature-web",
                      "iat": int(time.time()), "exp": int(time.time()) + 300,
                      "nonce": state["nonce"]}
            claims.update(state["claims"])
            signing_key = pem
            if state["bad_signature"]:
                signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            signed = jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "key-1"})
            content = {"access_token": "secret-access-token", "token_type": "Bearer",
                       "expires_in": 300, "id_token": signed}
        else:
            raise AssertionError(f"Unexpected request: {req.url}")
        response._content = json.dumps(content).encode()
        return response

    monkeypatch.setattr(requests.sessions.Session, "send", send)
    return state


def complete_login(client, oidc):
    response = login_start(client)
    assert response.status_code == 302
    query = parse_qs(urlparse(response.location).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["ui_locales"] == ["fr"]  # the identity provider's login page follows the application language
    oidc["nonce"], oidc["challenge"] = query["nonce"][0], query["code_challenge"][0]
    return client.get("/auth/callback", query_string={"code": "code", "state": query["state"][0]}, base_url="https://web.example")


def test_real_oidc_flow_pkce_server_session_and_logout(app, oidc, monkeypatch):
    client = app.test_client()
    response = complete_login(client, oidc)
    assert response.status_code == 302
    assert oidc["exchange"].headers["Authorization"].startswith("Basic ")
    cookie = response.headers["Set-Cookie"]
    assert "secret-access-token" not in cookie
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=Lax" in cookie
    with client.session_transaction(base_url="https://web.example") as stored:
        assert stored["access_token"] == "secret-access-token"
        assert isinstance(stored["id_token"], str) and stored["id_token"]
        assert all(not key.startswith("_state_") for key in stored)
    assert client.post("/logout", base_url="https://web.example").status_code == 400
    # Render a protected page using a harmless, authorized API response.
    from nature30 import api
    monkeypatch.setattr(api, "departments", lambda: [])
    page = client.get("/", base_url="https://web.example")
    csrf_token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
    logout = client.post("/logout", data={"csrf_token": csrf_token}, base_url="https://web.example", headers={"Referer": "https://web.example/"})
    assert logout.status_code == 302
    # RP-initiated logout: the Keycloak browser session is ended too, then the user lands on /login.
    end_session = urlparse(logout.location)
    assert end_session.scheme == "https" and end_session.netloc == "iam.example"
    assert end_session.path == "/realms/nature/protocol/openid-connect/logout"
    query = parse_qs(end_session.query)
    assert query["post_logout_redirect_uri"] == ["https://web.example/login"]
    assert query["client_id"] == ["nature-web"] and query["id_token_hint"][0]
    assert client.get("/", base_url="https://web.example").location.endswith("/login")


@pytest.mark.parametrize("changes", [
    {"aud": "other", "azp": "nature-web"},
    {"iss": "https://attacker.example"},
    {"exp": 1},
    {"nonce": "wrong", "nonce_supported": False},
])
def test_invalid_id_token_rejected(app, oidc, changes):
    oidc["claims"] = changes
    client = app.test_client()
    result = complete_login(client, oidc)
    assert result.status_code == 401
    with client.session_transaction(base_url="https://web.example") as stored:
        assert "access_token" not in stored


def test_callback_rejects_bad_state(app, oidc):
    client = app.test_client()
    login_start(client)
    result = client.get("/auth/callback?code=x&state=wrong", base_url="https://web.example")
    assert result.status_code == 401 and oidc["exchange"] is None


def test_invalid_signature_rejected(app, oidc):
    oidc["bad_signature"] = True
    result = complete_login(app.test_client(), oidc)
    assert result.status_code == 401


def test_public_client_and_session_rotation(app, oidc):
    app.config["OIDC_CLIENT_SECRET"] = None
    client = app.test_client()
    initial = csrf(client)
    old_sid = client.get_cookie("__Host-nature30", domain="web.example").value
    response = client.post("/login", data={"csrf_token": initial}, headers={"Referer": "https://web.example/login"}, base_url="https://web.example")
    query = parse_qs(urlparse(response.location).query)
    login_sid = client.get_cookie("__Host-nature30", domain="web.example").value
    assert old_sid != login_sid
    oidc["nonce"], oidc["challenge"] = query["nonce"][0], query["code_challenge"][0]
    result = client.get("/auth/callback", query_string={"code": "code", "state": query["state"][0]}, base_url="https://web.example")
    assert result.status_code == 302 and "Authorization" not in oidc["exchange"].headers
    assert login_sid != client.get_cookie("__Host-nature30", domain="web.example").value
    with app.session_interface.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM sessions WHERE sid IN (?, ?)", (old_sid, login_sid)).fetchone()[0] == 0


def auth_session(client, token):
    with client.session_transaction(base_url="https://web.example") as stored:
        stored["access_token"] = token
        stored["expires_at"] = time.time() + 300


def test_api_is_authoritative_per_request_and_fragment_isolation(app, monkeypatch):
    calls = []

    def get(method, url, **kwargs):
        assert method == "GET"
        calls.append((url, kwargs))
        token = kwargs["headers"]["Authorization"]
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        response.url = url
        if url.endswith("/departments"):
            data = {"departments": [{"id": "finance", "name": "Finance"}]}
        elif url.endswith("/projections"):
            if token != "Bearer manager" or kwargs["params"]["department_id"] != "finance":
                response.status_code = 403
                data = {"message": "secret outside scope"}
            else:
                data = {"department": {"id": "finance", "name": "Finance"}, "months": [
                    {"month": "2027-01", "baseline": "100.25", "scenario": "110.25", "delta": "10.00",
                     "baseline_nature30": "100.25", "baseline_external": "0", "delta_nature30": "10", "delta_external": "0"}]}
        elif url.endswith("/scenarios"):
            # The dashboard loads the department's scenarios for the local simulation panel, with the user's token.
            assert kwargs["params"]["department_id"] == "finance"
            data = {"scenarios": [{"id": 4, "name": "Renfort", "status": "approved", "kind": "recruitment",
                                   "department_id": 1, "target_type": "team", "target_id": 11,
                                   "start_date": "2027-01-01", "end_date": "2027-12-31", "stale": False,
                                   "impacts": {"2027-01": {"nature30": "10.00", "external": "0.00"}}}],
                    "next_offset": None}
        else:
            raise AssertionError(url)
        response._content = json.dumps(data).encode()
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests, "request", get)
    manager = app.test_client()
    colleague = app.test_client()
    auth_session(manager, "manager")
    auth_session(colleague, "colleague")
    good = manager.get("/", base_url="https://web.example")
    assert good.status_code == 200 and "CHF\u00a0100".encode() in good.data
    assert b"manager" not in good.data
    # The simulation dataset is embedded as non-executable JSON (CSP-safe) and carries the composable scenario.
    assert b'<script type="application/json" id="simulation-data">' in good.data
    assert b'"name": "Renfort"' in good.data and b'data-sim-scenario="4"' in good.data
    bad = manager.get("/?department_id=rh", headers={"HX-Request": "true"}, base_url="https://web.example")
    assert bad.status_code == 403 and b"secret outside scope" not in bad.data and b"100.25" not in bad.data
    denied = colleague.get("/", base_url="https://web.example")
    assert denied.status_code == 403 and b"100.25" not in denied.data
    assert all(call[1]["allow_redirects"] is False for call in calls)
    assert all("Authorization" in call[1]["headers"] for call in calls)


def test_dashboard_summarizes_the_authorized_months_and_handles_zero_values(app, monkeypatch):
    from decimal import Decimal
    from nature30 import api

    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    monkeypatch.setattr(api, "projections", lambda department_id: {
        "department": {"id": 1, "name": "Finance"},
        "months": [
            {"month": "2027-01", "baseline": Decimal("100.25"), "scenario": Decimal("110.25"), "delta": Decimal("10"),
             "baseline_nature30": Decimal("100.25"), "baseline_external": Decimal("0"), "delta_nature30": Decimal("5"), "delta_external": Decimal("5")},
            {"month": "2027-02", "baseline": Decimal("0"), "scenario": Decimal("0"), "delta": Decimal("0"),
             "baseline_nature30": Decimal("0"), "baseline_external": Decimal("0"), "delta_nature30": Decimal("0"), "delta_external": Decimal("0")},
        ],
    })
    client = app.test_client()
    auth_session(client, "manager")
    response = client.get("/", base_url="https://web.example", headers={"HX-Request": "true"})
    assert response.status_code == 200
    # Aggregates are shown in whole francs with the Swiss apostrophe grouping and the unit in front.
    assert "CHF\u00a0100".encode() in response.data          # reference 100.25 -> 100
    assert "CHF\u00a0110".encode() in response.data          # projection 110.25 -> 110
    assert "CHF\u00a010".encode() in response.data           # delta
    assert "CHF\u00a0105".encode() in response.data and "CHF\u00a05".encode() in response.data
    assert "janv. 2027".encode() in response.data and "févr. 2027".encode() in response.data
    # Ratios use the Swiss-French comma decimal and an explicit sign: 10 / 100.25 = +9.98 %.
    assert "+9,98\u00a0% de la référence".encode() in response.data
    points = re.findall(rb'<polyline points="([^"]+)"', response.data)
    assert len(points) == 2
    assert all(re.fullmatch(rb"\d+\.\d+,\d+\.\d+( \d+\.\d+,\d+\.\d+)*", value) for value in points)
    monkeypatch.setattr(api, "projections", lambda department_id: {
        "department": {"id": 1, "name": "Finance"},
        "months": [{"month": "2027-01", "baseline": 0, "scenario": 0, "delta": 0,
                    "baseline_nature30": 0, "baseline_external": 0, "delta_nature30": 0, "delta_external": 0}],
    })
    zero = client.get("/", base_url="https://web.example", headers={"HX-Request": "true"})
    # A flat series is centred on a symmetric axis instead of lying on the bottom gridline.
    assert zero.status_code == 200 and b'points="0.00,50.00"' in zero.data


def test_projection_rejects_inconsistent_nature_breakdown(app, monkeypatch):
    from flask import session
    from nature30 import api

    def request_api(method, url, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps({
            "department": {"id": 1, "name": "Finance"},
            "months": [{"month": "2026-01", "baseline": "100", "scenario": "120", "delta": "20",
                        "baseline_nature30": "100", "baseline_external": "0",
                        "delta_nature30": "10", "delta_external": "5"}],
        }).encode()
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests, "request", request_api)
    with app.test_request_context("/"):
        session["access_token"] = "token"
        with pytest.raises(api.APIError, match="incohérentes") as error:
            api.projections("1")
        assert error.value.status == 502


def test_scenarios_escape_and_api_failure(app, monkeypatch):
    from nature30 import api
    monkeypatch.setattr(api, "scenarios", lambda offset: ([{"name": "<script>alert(1)</script>", "status": "soumis"}], 100))
    client = app.test_client()
    auth_session(client, "token")
    result = client.get("/scenarios", base_url="https://web.example")
    assert b"&lt;script&gt;" in result.data and b"<script>alert" not in result.data
    assert b"offset=100" in result.data
    def fail(offset):
        raise api.APIError(403, "Accès refusé")
    monkeypatch.setattr(api, "scenarios", fail)
    assert client.get("/scenarios", base_url="https://web.example").status_code == 403


def test_scenarios_list_never_offers_preview_of_stale_scenarios(app, monkeypatch):
    from nature30 import api
    base = {"department_id": 3, "kind": "recruitment", "target_type": "team", "target_id": 31,
            "start_date": "2027-01-01", "end_date": "2027-12-31", "impact_total": "10.00"}
    items = [dict(base, id=5, name="Refusé périmé", status="rejected", stale=True),
             dict(base, id=4, name="Soumis périmé", status="submitted", stale=True),
             dict(base, id=10, name="Soumis courant", status="submitted", stale=False)]
    monkeypatch.setattr(api, "scenarios", lambda offset: (items, None))
    client = app.test_client()
    auth_session(client, "finance")
    page = client.get("/scenarios", base_url="https://web.example").get_data(as_text=True)
    # The API refuses (409) any preview of a scenario whose department data changed: do not link to it.
    assert "/scenarios/5/preview" not in page and "/scenarios/4/preview" not in page
    assert "/scenarios/10/preview" in page
    assert "Aperçu indisponible (effectifs modifiés)" in page
    assert page.count("Périmé</span>") == 1


def test_health_headers_expiration_and_csrf(app):
    client = app.test_client()
    health = client.get("/health", base_url="https://web.example")
    assert health.status_code == 200 and health.headers["Cache-Control"] == "no-store"
    assert client.post("/login", base_url="https://web.example").status_code == 400
    with client.session_transaction(base_url="https://web.example") as stored:
        stored["access_token"] = "expired"
        stored["expires_at"] = time.time() - 1
    assert client.get("/", base_url="https://web.example").location.endswith("/login")


def test_scenario_actions_confirm_and_forward_identity(app, monkeypatch):
    from nature30 import api
    calls = []
    item = {"id": 7, "department_id": 1, "name": "Projet", "status": "submitted",
            "kind": "recruitment", "reason": "Besoin fictif", "target_type": "team", "target_id": 11,
            "start_date": "2026-01-01", "end_date": "2026-02-28", "parameters": {"etp": "1"}, "author": "manager"}
    monkeypatch.setattr(api, "scenarios", lambda offset: ([item], None))
    monkeypatch.setattr(api, "scenario", lambda scenario_id: item)
    monkeypatch.setattr(api, "projections", lambda department_id, scenario_id: {
        "months": [{"baseline": 100, "scenario": 120, "baseline_nature30": 100,
                    "baseline_external": 0, "delta_nature30": 20, "delta_external": 0}]})
    monkeypatch.setattr(api, "post", lambda path, payload=None: calls.append((path, payload)) or {})
    client = app.test_client()
    auth_session(client, "finance")
    page = client.get("/scenarios", base_url="https://web.example")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
    headers = {"Referer": "https://web.example/scenarios"}
    rejected = client.post("/scenarios/7/decision", data={"csrf_token": token, "decision": "reject"}, headers=headers, base_url="https://web.example")
    assert rejected.status_code == 400 and not calls
    assert "Indiquez le motif du refus." in rejected.get_data(as_text=True)
    approval = client.post("/scenarios/7/decision", data={"csrf_token": token, "decision": "approve"}, headers=headers, base_url="https://web.example")
    assert approval.status_code == 200 and b"Projet" in approval.data and "CHF\u00a020".encode() in approval.data
    assert "Besoin fictif" in approval.get_data(as_text=True) and not calls
    confirmation = client.post("/scenarios/7/decision", data={"csrf_token": token, "decision": "reject", "reason": "À revoir"}, headers=headers, base_url="https://web.example")
    assert confirmation.status_code == 200 and not calls
    result = client.post("/scenarios/7/decision", data={"csrf_token": token, "decision": "reject", "reason": "À revoir", "confirm": "yes"}, headers=headers, base_url="https://web.example")
    assert result.status_code == 302 and calls == [("/api/v1/scenarios/7/decision", {"decision": "reject", "reason": "À revoir"})]
    denied = lambda path, payload=None: (_ for _ in ()).throw(api.APIError(403, "Accès refusé"))
    monkeypatch.setattr(api, "post", denied)
    result = client.post("/scenarios/7/submit", data={"csrf_token": token, "confirm": "yes"}, headers=headers, base_url="https://web.example")
    assert result.status_code == 403


@pytest.mark.parametrize(("kind", "target", "parameters"), [
    ("recruitment", "team:11", {"monthly_salary": "8000.00", "etp": "1.00"}),
    ("retirement", "employee:101", {}),
    ("activity_change", "employee:101", {"etp": "0.80"}),
    ("salary_adjustment", "team:11", {"percent": "-5.25"}),
    ("temporary_staff", "team:11", {"monthly_salary": "6000.00", "etp": "0.50"}),
    ("external_service", "team:11", {"monthly_cost": "2000.00"}),
])
def test_creation_and_preview_use_api_contract(app, monkeypatch, kind, target, parameters):
    calls = []

    def request_api(method, url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer manager-token"
        calls.append((method, url, kwargs))
        response = requests.Response()
        response.status_code = 201 if method == "POST" else 200
        response.url = url
        if url.endswith("/departments"):
            data = {"departments": [{"id": 1, "name": "Finance"}]}
        elif url.endswith("/targets"):
            assert kwargs["params"] == {"department_id": "1"}
            data = {"teams": [{"id": 11, "name": "Équipe"}], "employees": [{"id": 101, "name": "Personne", "team_id": 11}],
                    "horizon": {"start": "2026-01-01", "end": "2027-12-31"}}
        elif url.endswith("/scenarios"):
            assert method == "POST"
            payload = kwargs["json"]
            target_type, target_id = target.split(":")
            assert payload == {"department_id": 1, "name": "Projet", "reason": "Besoin", "kind": kind,
                               "target_type": target_type, "target_id": int(target_id), "start_date": "2026-01-01",
                               "end_date": "2027-12-31" if kind == "retirement" else "2026-12-31", "parameters": parameters}
            data = {"scenario": {"id": 7, "department_id": 1}}
        elif url.endswith("/scenarios/7"):
            data = {"scenario": {"id": 7, "department_id": 1, "name": "Projet", "reason": "Besoin",
                                 "kind": kind, "target_type": target.split(":")[0], "target_id": int(target.split(":")[1]),
                                 "start_date": "2026-01-01", "end_date": "2026-12-31", "parameters": parameters,
                                 "status": "draft", "author": "manager"}}
        elif url.endswith("/projections"):
            assert kwargs["params"] == {"department_id": "1", "scenario_id": 7}
            data = {"department": {"id": 1, "name": "Finance"}, "months": [
                {"month": "2026-01", "baseline": "100.00", "scenario": "120.00", "delta": "20.00",
                 "baseline_nature30": "100.00", "baseline_external": "0", "delta_nature30": "20", "delta_external": "0"}]}
        else:
            raise AssertionError(url)
        response._content = json.dumps(data).encode()
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests, "request", request_api)
    client = app.test_client()
    auth_session(client, "manager-token")
    form = client.get("/scenarios/new", base_url="https://web.example")
    assert form.status_code == 200 and b"manager-token" not in form.data
    token = re.search(rb'name="csrf_token" value="([^"]+)"', form.data).group(1).decode()
    fields = {"csrf_token": token, "department_id": "1", "name": "Projet", "reason": "Besoin", "kind": kind,
              "target": target, "start_date": "2026-01-01",
              "end_date": "2027-12-31" if kind == "retirement" else "2026-12-31", **parameters}
    result = client.post("/scenarios/new", data=fields, base_url="https://web.example", headers={"Referer": "https://web.example/scenarios/new"})
    assert result.status_code == 302 and result.location.endswith("/scenarios/7/preview?department_id=1")
    preview = client.get(result.location, base_url="https://web.example")
    assert preview.status_code == 200 and "CHF\u00a0120".encode() in preview.data and b"manager-token" not in preview.data
    assert "Aperçu non publié" in preview.get_data(as_text=True)
    assert "Projection de référence" not in preview.get_data(as_text=True)
    assert all(call[2]["allow_redirects"] is False for call in calls)


def test_retirement_end_date_is_explicit_and_invalid_date_preserves_input(app, monkeypatch):
    from nature30 import api
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    monkeypatch.setattr(api, "targets", lambda department_id: {
        "teams": [], "employees": [{"id": 101, "name": "Alice"}],
        "horizon": {"start": "2026-01-01", "end": "2027-12-31"},
    })
    calls = []
    monkeypatch.setattr(api, "post", lambda path, payload: calls.append(payload))
    client = app.test_client()
    auth_session(client, "manager")
    form = client.get("/scenarios/new", base_url="https://web.example")
    assert "31/12/2027" in form.get_data(as_text=True)
    token = re.search(rb'name="csrf_token" value="([^"]+)"', form.data).group(1).decode()
    fields = {"csrf_token": token, "department_id": "1", "name": "Départ", "reason": "À anticiper",
              "kind": "retirement", "target": "employee:101",
              "start_date": "2026-12-08", "end_date": "2026-12-31"}
    response = client.post("/scenarios/new", data=fields, headers={"Referer": "https://web.example/scenarios/new"},
                           base_url="https://web.example")
    assert response.status_code == 400
    assert "31/12/2027" in response.get_data(as_text=True)
    assert "À anticiper" in response.get_data(as_text=True)
    assert not calls


def test_creation_csrf_invalid_target_and_api_refusal(app, monkeypatch):
    from nature30 import api
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    monkeypatch.setattr(api, "targets", lambda department_id: {"teams": [{"id": 11, "name": "Equipe"}],
        "employees": [{"id": 101, "name": "Alice"}], "horizon": {"start": "2026-01-01", "end": "2027-12-31"}})
    calls = []
    def deny(path, payload=None):
        calls.append(payload)
        raise api.APIError(403, "Accès refusé")
    monkeypatch.setattr(api, "post", deny)
    client = app.test_client()
    auth_session(client, "colleague")
    form = client.get("/scenarios/new", base_url="https://web.example")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', form.data).group(1).decode()
    fields = {"department_id": "1", "name": "Projet", "reason": "Besoin", "kind": "retirement",
              "target": "team:11", "start_date": "2026-01-01", "end_date": "2027-12-31"}
    headers = {"Referer": "https://web.example/scenarios/new"}
    assert client.post("/scenarios/new", data=fields, headers=headers, base_url="https://web.example").status_code == 400
    assert not calls
    fields["csrf_token"] = token
    invalid = client.post("/scenarios/new", data=fields, headers=headers, base_url="https://web.example")
    assert invalid.status_code == 400 and b"Projet" in invalid.data and not calls
    fields["target"] = "employee:101"
    assert client.post("/scenarios/new", data=fields, headers=headers, base_url="https://web.example").status_code == 403
    assert len(calls) == 1


def test_preview_and_targets_refusals_do_not_leak(app, monkeypatch):
    from nature30 import api
    client = app.test_client()
    auth_session(client, "restricted")
    monkeypatch.setattr(api, "departments", lambda: [{"id": 1, "name": "Finance"}])
    def denied(*args):
        raise api.APIError(403, "Accès refusé")
    monkeypatch.setattr(api, "targets", denied)
    monkeypatch.setattr(api, "projections", denied)
    assert client.get("/scenarios/new?department_id=2", base_url="https://web.example").status_code == 403
    result = client.get("/scenarios/7/preview?department_id=2", base_url="https://web.example")
    assert result.status_code == 403 and b"Finance" not in result.data
    assert client.get("/scenarios/7/preview?department_id=bad", base_url="https://web.example").status_code == 400
