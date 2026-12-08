import json
import re
from datetime import date
from decimal import Decimal

import requests
from flask import current_app, session


class APIError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message
        super().__init__(message)


def call(method, path, params=None, payload=None, token=None):
    try:
        response = requests.request(
            method,
            current_app.config["API_BASE_URL"] + path,
            params=params,
            json=payload,
            headers={"Authorization": "Bearer " + (token or session["access_token"]), "Accept": "application/json"},
            timeout=8,
            allow_redirects=False,
            stream=True,
        )
        with response:
            if response.status_code == 401:
                raise APIError(401, "Votre session n'est plus valide. Reconnectez-vous.")
            if response.status_code == 403:
                raise APIError(403, "Votre rôle ou votre département ne vous autorise pas cette action ou cette donnée.")
            if response.status_code == 404:
                raise APIError(404, "L'élément demandé est introuvable ou inaccessible.")
            if response.status_code == 409 and method == "GET" and path == "/api/v1/projections" and params and "scenario_id" in params:
                raise APIError(409, "Les sources de ce scénario ont changé ou leur empreinte manque. Recréez le scénario avant de le prévisualiser.")
            if response.status_code in (400, 409):
                raise APIError(response.status_code, "Cette action est invalide ou le scénario a changé. Vérifiez son état et réessayez.")
            if response.status_code not in (200, 201):
                message = "Le service de données a rencontré une erreur."
                if method == "POST":
                    message += " Le résultat de l'action est incertain : vérifiez la liste avant de réessayer."
                raise APIError(502, message)
            body = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                body.extend(chunk)
                if len(body) > 2 * 1024 * 1024:
                    raise APIError(502, "La réponse du service de données est trop volumineuse.")
            data = json.loads(body, parse_float=Decimal)
            if not isinstance(data, dict):
                raise ValueError()
            return data
    except APIError:
        raise
    except (requests.RequestException, ValueError, TypeError, UnicodeError):
        message = "Le service de données est indisponible ou sa réponse est invalide."
        if method == "POST":
            message += " Le résultat de l'action est incertain : vérifiez la liste avant de réessayer."
        raise APIError(502, message) from None


def get(path, params=None, token=None):
    return call("GET", path, params=params, token=token)


def post(path, payload=None):
    return call("POST", path, payload=payload)


def me(token=None):
    data = get("/api/v1/me", token=token)
    roles, permissions = data.get("roles"), data.get("permissions")
    if (not isinstance(roles, list) or not isinstance(permissions, list)
            or not all(isinstance(r, dict) and isinstance(r.get("key"), str) and isinstance(r.get("label"), str)
                       for r in roles)
            or not all(isinstance(p, dict) and isinstance(p.get("key"), str) and isinstance(p.get("label"), str)
                       and isinstance(p.get("scope_label"), str) for p in permissions)):
        raise APIError(502, "Les informations d'identité reçues sont invalides.")
    return data


def roles_catalog():
    data = get("/api/v1/roles")
    if (not isinstance(data.get("roles"), list) or not isinstance(data.get("permissions"), list)
            or not isinstance(data.get("rules"), list)):
        raise APIError(502, "Le catalogue des rôles reçu est invalide.")
    return data


def publications():
    data = get("/api/v1/reconciliations", {"limit": 100})
    items = data.get("reconciliations")
    if not isinstance(items, list) or not all(
        isinstance(r, dict) and type(r.get("version")) is int and isinstance(r.get("created_at"), str)
        and isinstance(r.get("scenario_ids"), list) for r in items
    ):
        raise APIError(502, "L'historique des publications reçu est invalide.")
    return items


def employees(department_id):
    data = get("/api/v1/employees", {"department_id": department_id})
    teams = data.get("teams")
    if not isinstance(teams, list) or not all(
        isinstance(t, dict) and isinstance(t.get("name"), str) and isinstance(t.get("members"), list)
        for t in teams
    ):
        raise APIError(502, "La liste des effectifs reçue est invalide.")
    return data


def departments():
    data = get("/api/v1/departments")
    items = data.get("departments")
    if not isinstance(items, list) or not all(
        isinstance(x, dict) and isinstance(x.get("id"), (str, int)) and not isinstance(x.get("id"), bool)
        and isinstance(x.get("name"), str) for x in items
    ):
        raise APIError(502, "La liste des départements reçue est invalide.")
    return items


def projections(department_id, scenario_id=None):
    params = {"department_id": department_id}
    if scenario_id is not None:
        params["scenario_id"] = scenario_id
    data = get("/api/v1/projections", params)
    department, months = data.get("department"), data.get("months")
    if not isinstance(department, dict) or str(department.get("id")) != department_id or not isinstance(department.get("name"), str) or not isinstance(months, list):
        raise APIError(502, "Les projections reçues sont invalides.")
    for row in months:
        if not isinstance(row, dict) or not isinstance(row.get("month"), str):
            raise APIError(502, "Les projections reçues sont invalides.")
        for field in ("baseline", "scenario", "delta", "baseline_nature30", "baseline_external",
                      "delta_nature30", "delta_external"):
            value = row.get(field)
            if isinstance(value, str) and len(value) <= 32 and re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                value = Decimal(value)
            if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or not Decimal(value).is_finite() or abs(value) >= Decimal("1e24"):
                raise APIError(502, "Les projections reçues sont invalides.")
            row[field] = value
        if (row["baseline"] != row["baseline_nature30"] + row["baseline_external"]
                or row["delta"] != row["delta_nature30"] + row["delta_external"]
                or row["scenario"] != row["baseline"] + row["delta"]):
            raise APIError(502, "Les projections reçues sont incohérentes.")
    return data


def targets(department_id):
    data = get("/api/v1/targets", {"department_id": department_id})
    for field in ("teams", "employees"):
        items = data.get(field)
        if not isinstance(items, list) or not all(
            isinstance(item, dict) and type(item.get("id")) is int and item["id"] > 0
            and isinstance(item.get("name"), str) for item in items
        ):
            raise APIError(502, "La liste des cibles reçue est invalide.")
    horizon = data.get("horizon")
    try:
        if not isinstance(horizon, dict):
            raise ValueError()
        start, end = (date.fromisoformat(horizon[field]) for field in ("start", "end"))
        if (start.isoformat() != horizon["start"] or end.isoformat() != horizon["end"]
                or start > end):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise APIError(502, "La période de projection reçue est invalide.") from None
    return data


def scenario(scenario_id):
    item = get(f"/api/v1/scenarios/{scenario_id}").get("scenario")
    if (not isinstance(item, dict) or item.get("id") != scenario_id
            or type(item.get("department_id")) is not int or item["department_id"] <= 0
            or any(not isinstance(item.get(field), str) for field in (
                "name", "reason", "kind", "target_type", "start_date", "end_date", "status", "author"))
            or type(item.get("target_id")) is not int or item["target_id"] <= 0
            or not isinstance(item.get("parameters"), dict)):
        raise APIError(502, "Les informations du scénario reçues sont invalides.")
    return item


def scenarios(offset=0):
    data = get("/api/v1/scenarios", {"offset": offset} if offset else None)
    items = data.get("scenarios")
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise APIError(502, "La liste des scénarios reçue est invalide.")
    for item in items:
        for field in ("name", "title", "status", "department_name"):
            if item.get(field) is not None and not isinstance(item[field], str):
                raise APIError(502, "La liste des scénarios reçue est invalide.")
    next_offset = data.get("next_offset")
    if next_offset is not None and (type(next_offset) is not int or next_offset <= offset or next_offset > 9999999):
        raise APIError(502, "La pagination des scénarios reçue est invalide.")
    return items, next_offset
