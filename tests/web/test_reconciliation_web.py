import re
import sys
import time
from pathlib import Path

import pytest
from werkzeug.datastructures import MultiDict

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web"))

from nature30 import api, create_app


@pytest.fixture
def app(store):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-key-not-used-in-production-123456789",
        "OIDC_ISSUER": "https://iam.example/realms/nature",
        "OIDC_CLIENT_ID": "nature-web",
        "OIDC_REDIRECT_URI": "https://web.example/auth/callback",
        "API_BASE_URL": "https://api.example",
        "SESSION_DB_PATH": str(store / "sessions.sqlite"),
    })


@pytest.fixture
def flow(app, monkeypatch):
    client = app.test_client()
    with client.session_transaction(base_url="https://web.example") as stored:
        stored["access_token"] = "test-token"
        stored["expires_at"] = time.time() + 300
    pages = {
        0: ([{"id": 1, "name": "Projet <A>", "status": "approved"},
             {"id": 2, "name": "Brouillon", "status": "draft"}], 100),
        100: ([{"id": 3, "name": "Projet B", "status": "approved"}], None),
    }
    calls = []
    monkeypatch.setattr(api, "scenarios", lambda offset: pages.get(offset, ([], None)))
    monkeypatch.setattr(api, "post", lambda path, payload: calls.append((path, payload)) or {
        "reconciliation": {"id": 42, "version": 7, "replayed": False}
    })
    page = client.get("/reconciliations", base_url="https://web.example")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
    return client, pages, calls, token


def post(client, route, token, fields):
    data = MultiDict([("csrf_token", token), *fields])
    return client.post(route, data=data, base_url="https://web.example",
                       headers={"Referer": "https://web.example/reconciliations"})


def test_list_is_paginated_filtered_and_escaped(flow):
    client, _, calls, _ = flow
    page = client.get("/reconciliations?offset=0", base_url="https://web.example")
    assert page.status_code == 200
    assert b"Projet &lt;A&gt;" in page.data and b"Brouillon" not in page.data
    assert b"offset=100" in page.data
    assert "remplace le jeu publié" in page.get_data(as_text=True)
    second = client.get("/reconciliations?offset=100", base_url="https://web.example")
    assert b"Projet B" in second.data and b"Projet &lt;A&gt;" not in second.data
    assert b"offset=0" in second.data and not calls


def test_selection_confirmation_then_publication_and_replay_protection(flow):
    client, _, calls, token = flow
    fields = [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "1")]
    confirm = post(client, "/reconciliations/prepare", token, fields)
    assert confirm.status_code == 200 and not calls
    assert b"Projet &lt;A&gt;" in confirm.data and "n° 1" not in confirm.get_data(as_text=True)
    assert "remplace le jeu publié" in confirm.get_data(as_text=True)
    result = post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")])
    assert result.status_code == 200 and b"Version 7" in result.data
    assert calls == [("/api/v1/reconciliations", {"scenario_ids": [1]})]
    assert post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")]).status_code == 400
    assert len(calls) == 1


def test_base_only_requires_explicit_mode_and_confirmation(flow):
    client, _, calls, token = flow
    empty = [("offset", "0"), ("mode", "scenarios")]
    assert post(client, "/reconciliations/prepare", token, empty).status_code == 400
    fields = [("offset", "0"), ("mode", "base")]
    confirm = post(client, "/reconciliations/prepare", token, fields)
    assert confirm.status_code == 200 and b"Base seule" in confirm.data and not calls
    result = post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")])
    assert result.status_code == 200
    assert calls == [("/api/v1/reconciliations", {"scenario_ids": []})]


def test_second_page_selection_and_replayed_publication(flow, monkeypatch):
    client, _, calls, token = flow
    fields = [("offset", "100"), ("mode", "scenarios"), ("scenario_id", "3")]
    assert post(client, "/reconciliations/prepare", token, fields).status_code == 200
    def replay(path, payload):
        calls.append((path, payload))
        return {"reconciliation": {"version": 4, "replayed": True}}
    monkeypatch.setattr(api, "post", replay)
    result = post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")])
    assert result.status_code == 200
    assert "Version 4" in result.get_data(as_text=True)
    assert "publication identique déjà existante" in result.get_data(as_text=True)
    assert calls == [("/api/v1/reconciliations", {"scenario_ids": [3]})]


def test_invalid_publication_response_is_uncertain(flow, monkeypatch):
    client, _, _, token = flow
    fields = [("offset", "0"), ("mode", "base")]
    assert post(client, "/reconciliations/prepare", token, fields).status_code == 200
    monkeypatch.setattr(api, "post", lambda path, payload: {"reconciliation": {"version": "7"}})
    result = post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")])
    assert result.status_code == 502 and "peut-être réussi" in result.get_data(as_text=True)


@pytest.mark.parametrize("fields", [
    [("offset", "0"), ("mode", "base"), ("scenario_id", "1")],
    [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "1"), ("scenario_id", "1")],
    [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "01")],
    [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "-1")],
    [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "2147483648")],
    [("offset", "0"), ("offset", "100"), ("mode", "base")],
    [("offset", "1"), ("mode", "base")],
    [("offset", "00"), ("mode", "base")],
    [("offset", "10000000"), ("mode", "base")],
    [("offset", "0"), ("mode", "base"), ("mode", "scenarios")],
    [("offset", "0")],
])
def test_invalid_form_rejected_without_publication(flow, fields):
    client, _, calls, token = flow
    assert post(client, "/reconciliations/prepare", token, fields).status_code == 400
    assert not calls


@pytest.mark.parametrize("scenario_id", ["2", "3", "999"])
def test_nonapproved_or_other_page_rejected(flow, scenario_id):
    client, _, calls, token = flow
    response = post(client, "/reconciliations/prepare", token,
                    [("offset", "0"), ("mode", "scenarios"), ("scenario_id", scenario_id)])
    assert response.status_code == 409 and not calls


@pytest.mark.parametrize("change", ["status", "page", "name"])
def test_revalidate_before_confirm(flow, change):
    client, pages, calls, token = flow
    fields = [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "1")]
    assert post(client, "/reconciliations/prepare", token, fields).status_code == 200
    if change == "status":
        pages[0][0][0]["status"] = "rejected"
    elif change == "page":
        pages[0][0].pop(0)
    else:
        pages[0][0][0]["name"] = "Nouveau nom"
    assert post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")]).status_code == 409
    assert not calls


def test_confirmation_cannot_be_forged_or_altered(flow):
    client, _, calls, token = flow
    fields = [("offset", "0"), ("mode", "scenarios"), ("scenario_id", "1")]
    assert post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")]).status_code == 400
    assert post(client, "/reconciliations/prepare", token, fields).status_code == 200
    altered = [("offset", "0"), ("mode", "base"), ("confirm", "yes")]
    assert post(client, "/reconciliations/confirm", token, altered).status_code == 400
    assert not calls


@pytest.mark.parametrize("query", ["offset=1", "offset=-1", "offset=00", "offset=0&offset=100", "offset=0&x=1"])
def test_invalid_page_rejected(flow, query):
    client, _, calls, _ = flow
    assert client.get("/reconciliations?" + query, base_url="https://web.example").status_code == 400
    assert not calls


@pytest.mark.parametrize("status", [403, 409, 502])
def test_api_refusal_or_uncertain_result_is_visible(flow, monkeypatch, status):
    client, _, calls, token = flow
    fields = [("offset", "0"), ("mode", "base")]
    assert post(client, "/reconciliations/prepare", token, fields).status_code == 200
    def fail(path, payload):
        calls.append((path, payload))
        raise api.APIError(status, "Résultat incertain : vérifiez avant de réessayer.")
    monkeypatch.setattr(api, "post", fail)
    response = post(client, "/reconciliations/confirm", token, fields + [("confirm", "yes")])
    assert response.status_code == status and "Publication non confirmée" in response.get_data(as_text=True)
    assert len(calls) == 1
    if status == 409:
        assert "publication précédente est conservée" in response.get_data(as_text=True)
    if status == 502:
        assert "Résultat incertain" in response.get_data(as_text=True)


def test_csrf_required(flow):
    client, _, calls, _ = flow
    response = client.post("/reconciliations/prepare", data={"offset": "0", "mode": "base"},
                           base_url="https://web.example",
                           headers={"Referer": "https://web.example/reconciliations"})
    assert response.status_code == 400 and not calls
