import json
import re
from datetime import date
from decimal import Decimal

import requests
from flask import current_app, session


class APIError(Exception):
    def __init__(self, status, message, conflicts=None):
        self.status = status
        self.message = message
        self.conflicts = conflicts or []
        super().__init__(message)


def _read_conflicts(response):
    body = bytearray()
    for chunk in response.iter_content(chunk_size=16384):
        body.extend(chunk)
        if len(body) > 128 * 1024:
            raise APIError(502, "La réponse du service de données est trop volumineuse.")
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError):
        return []
    conflicts = payload.get("conflicts") if isinstance(payload, dict) else None
    if not isinstance(conflicts, list) or len(conflicts) > 4950:
        return []
    result = []
    for conflict in conflicts:
        if (not isinstance(conflict, dict) or set(conflict) != {"scenario_ids", "code"}
                or not isinstance(conflict["scenario_ids"], list)
                or len(conflict["scenario_ids"]) != 2
                or any(type(value) is not int or value <= 0 for value in conflict["scenario_ids"])
                or conflict["scenario_ids"][0] == conflict["scenario_ids"][1]
                or conflict["code"] != "overlapping_person_month"):
            return []
        result.append({"scenario_ids": conflict["scenario_ids"], "code": conflict["code"]})
    return result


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
                raise APIError(409, "Ce scénario est périmé : les effectifs ou la référence de son département ont changé depuis sa création. Recréez-le depuis la liste des scénarios (bouton « Recréer »).")
            if response.status_code == 409 and method == "POST" and path == "/api/v1/reconciliations/preview":
                conflicts = _read_conflicts(response)
                message = ("Les scénarios se chevauchent sur une même personne et un même mois."
                           if conflicts else "Les scénarios sont incompatibles ou les données ont changé.")
                raise APIError(409, message, conflicts)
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


def employees(department_id, search="", retiring=False, offset=0, limit=50):
    params = {"department_id": department_id, "offset": offset, "limit": limit}
    if search:
        params["search"] = search
    if retiring:
        params["retiring"] = "1"
    data = get("/api/v1/employees", params)
    teams = data.get("teams")
    pagination, totals, filters = data.get("pagination"), data.get("totals"), data.get("filters")
    salary_visible = data.get("salary_visible")
    if (not isinstance(teams, list) or type(salary_visible) is not bool
            or not isinstance(pagination, dict) or not isinstance(totals, dict)
            or filters != {"search": search, "retiring": retiring}
            or type(pagination.get("limit")) is not int or pagination["limit"] != limit
            or type(pagination.get("offset")) is not int or pagination["offset"] != offset
            or type(pagination.get("total")) is not int or pagination["total"] < 0
            or (pagination.get("previous_offset") is not None
                and type(pagination["previous_offset"]) is not int)
            or (pagination.get("next_offset") is not None
                and type(pagination["next_offset"]) is not int)
            or pagination.get("previous_offset") != (max(offset - limit, 0) if offset else None)
            or pagination.get("next_offset") != (
                offset + limit if offset + limit < pagination["total"] else None
            )):
        raise APIError(502, "La liste des effectifs reçue est invalide.")
    member_ids = []
    for team in teams:
        members = team.get("members") if isinstance(team, dict) else None
        if (not isinstance(team, dict) or type(team.get("id")) is not int or team["id"] <= 0
                or not isinstance(team.get("name"), str) or type(team.get("headcount")) is not int
                or team["headcount"] < 0 or not _decimal_text(team.get("etp"))
                or not isinstance(members, list)):
            raise APIError(502, "La liste des effectifs reçue est invalide.")
        if salary_visible and not _decimal_text(team.get("monthly_cost")):
            raise APIError(502, "Les agrégats salariaux reçus ne respectent pas les droits.")
        for member in members:
            if (not isinstance(member, dict) or type(member.get("id")) is not int
                    or member["id"] <= 0 or type(member.get("retiring")) is not bool
                    or not _decimal_text(member.get("etp"))):
                raise APIError(502, "La liste des effectifs reçue est invalide.")
            salary_fields = {"annual_salary", "monthly_cost"} & set(member)
            if ((salary_visible and salary_fields != {"annual_salary", "monthly_cost"})
                    or (not salary_visible and salary_fields)):
                raise APIError(502, "Les champs de salaire reçus ne respectent pas les droits.")
            if salary_visible and any(not _decimal_text(member[field]) for field in salary_fields):
                raise APIError(502, "Les champs de salaire reçus sont invalides.")
            member_ids.append(member["id"])
        if (salary_visible != ("monthly_cost" in team)
                or not isinstance(team.get("etp"), str)):
            raise APIError(502, "Les agrégats salariaux reçus ne respectent pas les droits.")
    if (len(member_ids) != min(limit, max(pagination["total"] - offset, 0))
            or len(set(member_ids)) != len(member_ids)
            or type(totals.get("people")) is not int or totals["people"] < 0
            or type(totals.get("retiring_people")) is not int or totals["retiring_people"] < 0
            or not _decimal_text(totals.get("etp"))):
        raise APIError(502, "Les totaux des effectifs reçus sont invalides.")
    total_salary_fields = {"cost", "retiring_cost"} & set(totals)
    if ((salary_visible and total_salary_fields != {"cost", "retiring_cost"})
            or (not salary_visible and total_salary_fields)):
        raise APIError(502, "Les agrégats salariaux reçus ne respectent pas les droits.")
    if salary_visible and any(not _decimal_text(totals[field]) for field in total_salary_fields):
        raise APIError(502, "Les agrégats salariaux reçus sont invalides.")
    return data


def _decimal_text(value):
    return isinstance(value, str) and len(value) <= 32 and re.fullmatch(r"\d+(?:\.\d+)?", value) is not None


def reconciliation_preview(scenario_ids):
    data = post("/api/v1/reconciliations/preview", {"scenario_ids": scenario_ids})
    returned_ids, scenarios, projections = (
        data.get("scenario_ids"), data.get("scenarios"), data.get("projections")
    )
    if (returned_ids != sorted(scenario_ids) or not isinstance(scenarios, list)
            or not isinstance(projections, list) or not projections):
        raise APIError(502, "L'aperçu combiné reçu est invalide.")
    if (len(scenarios) != len(scenario_ids)
            or [item.get("id") for item in scenarios if isinstance(item, dict)] != sorted(scenario_ids)
            or any(not isinstance(item, dict) or type(item.get("id")) is not int
                   or item["id"] <= 0 or type(item.get("department_id")) is not int
                   or item["department_id"] <= 0 or not isinstance(item.get("name"), str)
                   or not isinstance(item.get("department_name"), str) for item in scenarios)):
        raise APIError(502, "La sélection reçue dans l'aperçu combiné est invalide.")
    seen = set()
    for projection in projections:
        department = projection.get("department") if isinstance(projection, dict) else None
        months = projection.get("months") if isinstance(projection, dict) else None
        if (not isinstance(department, dict) or type(department.get("id")) is not int
                or department["id"] <= 0 or not isinstance(department.get("name"), str)
                or department["id"] in seen or not isinstance(months, list)):
            raise APIError(502, "L'aperçu combiné reçu est invalide.")
        seen.add(department["id"])
        _validate_projection_months(months, require_baseline_etp=True)
    coefficient = data.get("charges_coefficient")
    if not isinstance(coefficient, str) or not re.fullmatch(r"\d+(?:\.\d+)?", coefficient):
        raise APIError(502, "L'aperçu combiné reçu est invalide.")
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
    _validate_projection_months(months, convert=True)
    return data


def _validate_projection_months(months, convert=False, require_baseline_etp=False):
    for row in months:
        if not isinstance(row, dict) or not isinstance(row.get("month"), str):
            raise APIError(502, "Les projections reçues sont invalides.")
        values = {}
        fields = ["baseline", "scenario", "delta", "baseline_nature30", "baseline_external",
                  "delta_nature30", "delta_external"]
        if require_baseline_etp or "baseline_etp" in row:
            fields.append("baseline_etp")
        for field in fields:
            value = row.get(field)
            if isinstance(value, str) and len(value) <= 32 and re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                value = Decimal(value)
            if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or not Decimal(value).is_finite() or abs(value) >= Decimal("1e24"):
                raise APIError(502, "Les projections reçues sont invalides.")
            values[field] = value
            if convert:
                row[field] = value
        if (("baseline_etp" in values and values["baseline_etp"] < 0)
                or values["baseline"] != values["baseline_nature30"] + values["baseline_external"]
                or values["delta"] != values["delta_nature30"] + values["delta_external"]
                or values["scenario"] != values["baseline"] + values["delta"]):
            raise APIError(502, "Les projections reçues sont incohérentes.")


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


def scenarios(offset=0, department_id=None):
    params = {}
    if offset:
        params["offset"] = offset
    if department_id is not None:
        params["department_id"] = department_id
    data = get("/api/v1/scenarios", params or None)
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
