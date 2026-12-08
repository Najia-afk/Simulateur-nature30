import time
import hmac
import re
from datetime import date
from decimal import Decimal
from functools import wraps

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.exceptions import BadRequest

from . import api
from .identity import establish_session, provider

bp = Blueprint("web", __name__)

SCENARIO_PARAMETERS = {
    "recruitment": ("team", ("monthly_salary", "etp")),
    "retirement": ("employee", ()),
    "activity_change": ("employee", ("etp",)),
    "salary_adjustment": (None, ("percent",)),
    "temporary_staff": ("team", ("monthly_salary", "etp")),
    "external_service": ("team", ("monthly_cost",)),
}


@bp.app_template_filter("chf")
def chf(value):
    # Display only; calculations and rounding are the API's responsibility.
    return f"{Decimal(value):,.2f}".replace(",", " ") + " CHF"


def projection_summary(result):
    if not result or not result["months"]:
        return None
    months = result["months"]
    baseline = sum((Decimal(row["baseline"]) for row in months), Decimal("0"))
    projected = sum((Decimal(row["scenario"]) for row in months), Decimal("0"))
    maximum = max(Decimal(row[field]) for row in months for field in ("baseline", "scenario"))
    minimum = min(Decimal("0"), *(Decimal(row[field]) for row in months for field in ("baseline", "scenario")))
    span = maximum - minimum

    def points(field):
        return " ".join(
            f"{(index * 100 / max(len(months) - 1, 1)):.2f},"
            f"{(90 - float((Decimal(row[field]) - minimum) / span) * 80) if span else 90:.2f}"
            for index, row in enumerate(months)
        )

    return {
        "baseline": baseline,
        "projected": projected,
        "delta": projected - baseline,
        "nature30": sum((Decimal(row["baseline_nature30"]) + Decimal(row["delta_nature30"]) for row in months), Decimal("0")),
        "external": sum((Decimal(row["baseline_external"]) + Decimal(row["delta_external"]) for row in months), Decimal("0")),
        "minimum": minimum,
        "maximum": maximum,
        "baseline_points": points("baseline"),
        "scenario_points": points("scenario"),
    }


def authenticated(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("access_token") or session.get("expires_at", 0) <= time.time():
            session.clear()
            if request.headers.get("HX-Request") == "true":
                return render_template("_projection_error.html", message="Votre session a expiré. Reconnectez-vous."), 401
            return redirect(url_for("web.login"))
        return view(*args, **kwargs)
    return wrapped


@bp.app_errorhandler(api.APIError)
def api_error(error):
    if error.status == 401:
        session.clear()
    if request.headers.get("HX-Request") == "true":
        return render_template("_projection_error.html", message=error.message), error.status
    return render_template("error.html", status=error.status, message=error.message), error.status


@bp.app_errorhandler(400)
def bad_request(error):
    return render_template("error.html", status=400, message="La requête est invalide ou a expiré. Réessayez."), 400


@bp.get("/health")
def health():
    return {"status": "ok"}


@bp.get("/login")
def login():
    if session.get("access_token") and session.get("expires_at", 0) > time.time():
        return redirect(url_for("web.dashboard"))
    return render_template("login.html")


@bp.post("/login")
def start_login():
    session.clear()
    session.rotate()
    try:
        return provider().authorize_redirect(current_app.config["OIDC_REDIRECT_URI"])
    except Exception:
        return render_template("error.html", status=503, message="Le service de connexion est indisponible. Réessayez plus tard."), 503


@bp.get("/auth/callback")
def callback():
    try:
        # Authlib validates state, PKCE, signature, nonce, issuer, audience and expiry.
        client = provider()
        state = client.framework.get_state_data(session, request.args.get("state"))
        nonce = state.get("nonce") if state else None
        token = client.authorize_access_token(
            leeway=0,
            claims_options={
                "iss": {"essential": True, "value": current_app.config["OIDC_ISSUER"]},
                "aud": {"essential": True, "value": current_app.config["OIDC_CLIENT_ID"]},
            },
        )
        actual_nonce = token.get("userinfo", {}).get("nonce")
        if not isinstance(nonce, str) or not isinstance(actual_nonce, str) or not hmac.compare_digest(nonce, actual_nonce):
            raise ValueError("Invalid nonce")
        establish_session(token)
    except Exception:
        session.clear()
        return render_template("error.html", status=401, message="La connexion n'a pas pu être vérifiée. Recommencez."), 401
    return redirect(url_for("web.dashboard"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("web.login"))


@bp.get("/")
@authenticated
def dashboard():
    departments = api.departments()
    selected = request.args.get("department_id")
    if selected is not None and (not selected or len(selected) > 128):
        raise BadRequest()
    if selected is None and departments:
        selected = str(departments[0]["id"])
    # The API remains authoritative even for a forged department ID.
    result = api.projections(selected) if selected else None
    if request.headers.get("HX-Request") == "true":
        return render_template("_projection.html", result=result, summary=projection_summary(result))
    return render_template("dashboard.html", departments=departments, selected=selected, result=result,
                           summary=projection_summary(result))


@bp.get("/scenarios")
@authenticated
def scenarios():
    raw_offset = request.args.get("offset", "0")
    if not raw_offset.isascii() or not raw_offset.isdigit() or len(raw_offset) > 7:
        raise BadRequest()
    offset = int(raw_offset)
    items, next_offset = api.scenarios(offset)
    return render_template("scenarios.html", scenarios=items, offset=offset, next_offset=next_offset)


def _positive_id(value):
    if not isinstance(value, str) or not value.isascii() or not value.isdigit() or len(value) > 10:
        raise ValueError()
    parsed = int(value)
    if not 0 < parsed <= 2147483647:
        raise ValueError()
    return parsed


def _creation_form(department_id=None, values=None, error=None, status=200):
    departments = api.departments()
    if department_id is None and departments:
        department_id = str(departments[0]["id"])
    targets = api.targets(department_id) if department_id else {"teams": [], "employees": []}
    return render_template(
        "scenario_new.html", departments=departments, department_id=department_id,
        targets=targets, values=values or {}, error=error,
        horizon_end=date.fromisoformat(targets["horizon"]["end"]).strftime("%d/%m/%Y") if department_id else None,
    ), status


@bp.get("/scenarios/new")
@authenticated
def new_scenario():
    department_id = request.args.get("department_id")
    if department_id is not None:
        try:
            _positive_id(department_id)
        except ValueError:
            raise BadRequest() from None
    return _creation_form(department_id)


@bp.post("/scenarios/new")
@authenticated
def create_scenario():
    values = request.form.to_dict()
    department_id = values.get("department_id", "")
    try:
        department = _positive_id(department_id)
        kind = values.get("kind")
        target_type, target_id = values.get("target", "").split(":")
        target = _positive_id(target_id)
        if kind not in SCENARIO_PARAMETERS or target_type not in ("employee", "team"):
            raise ValueError()
        required_target, parameter_names = SCENARIO_PARAMETERS[kind]
        if required_target and target_type != required_target:
            raise ValueError()
        name, reason = values.get("name", "").strip(), values.get("reason", "").strip()
        if not name or len(name) > 120 or not reason or len(reason) > 1000:
            raise ValueError()
        start, end = values.get("start_date", ""), values.get("end_date", "")
        if date.fromisoformat(start).isoformat() != start or date.fromisoformat(end).isoformat() != end or start > end:
            raise ValueError()
        parameters = {}
        for field in parameter_names:
            value = values.get(field, "").strip()
            if len(value) > 20 or not re.fullmatch(r"-?\d+(?:\.\d{1,2})?", value):
                raise ValueError()
            parameters[field] = value
    except ValueError:
        # Invalid department IDs are never used in an upstream request.
        try:
            _positive_id(department_id)
        except ValueError:
            raise BadRequest() from None
        return _creation_form(department_id, values, "Vérifiez les champs, la cible, les dates et les paramètres requis pour ce type de scénario.", 400)
    horizon = api.targets(department_id)["horizon"]
    first, last = horizon["start"], horizon["end"]
    if start < first or end > last:
        message = f"Les dates doivent être comprises entre le {date.fromisoformat(first):%d/%m/%Y} et le {date.fromisoformat(last):%d/%m/%Y}."
        return _creation_form(department_id, values, message, 400)
    if kind == "retirement" and end != last:
        message = f"Pour une retraite, la fin de période doit être le {date.fromisoformat(last):%d/%m/%Y}."
        return _creation_form(department_id, values, message, 400)
    payload = {
        "department_id": department, "name": name, "reason": reason, "kind": kind,
        "target_type": target_type, "target_id": target, "start_date": start,
        "end_date": end, "parameters": parameters,
    }
    try:
        result = api.post("/api/v1/scenarios", payload)
    except api.APIError as error:
        if error.status == 400:
            return _creation_form(department_id, values, "Le service refuse ces données. Vérifiez la période, la cible et les limites des paramètres.", 400)
        raise
    scenario = result.get("scenario")
    if not isinstance(scenario, dict) or type(scenario.get("id")) is not int or scenario["id"] <= 0 or scenario.get("department_id") != department:
        raise api.APIError(502, "La création a peut-être réussi mais la réponse est invalide. Vérifiez la liste avant de réessayer.")
    flash("Brouillon créé. Cet aperçu ne publie pas la projection.")
    return redirect(url_for("web.preview_scenario", scenario_id=scenario["id"], department_id=department))


@bp.get("/scenarios/<int:scenario_id>/preview")
@authenticated
def preview_scenario(scenario_id):
    department_id = request.args.get("department_id", "")
    try:
        _positive_id(department_id)
        if scenario_id < 1:
            raise ValueError()
    except ValueError:
        raise BadRequest() from None
    result = api.projections(department_id, scenario_id)
    item = api.scenario(scenario_id)
    return render_template("scenario_preview.html", result=result, scenario_id=scenario_id,
                           item=item, summary=projection_summary(result))


def _scenario_confirmation(scenario_id, action, reason):
    item = api.scenario(scenario_id)
    summary = None
    result = None
    if action != "reject":
        result = api.projections(str(item["department_id"]), scenario_id)
        summary = projection_summary(result)
    return render_template("confirm.html", scenario_id=scenario_id, action=action, reason=reason,
                           item=item, impact=summary["delta"] if summary else None,
                           months_count=len(result["months"]) if result else 0)


@bp.post("/scenarios/<int:scenario_id>/submit")
@authenticated
def submit_scenario(scenario_id):
    if scenario_id < 1:
        raise BadRequest()
    if request.form.get("confirm") != "yes":
        return _scenario_confirmation(scenario_id, "submit", "")
    api.post(f"/api/v1/scenarios/{scenario_id}/submit")
    flash("La soumission a été transmise au service de données.")
    return redirect(url_for("web.scenarios"))


@bp.post("/scenarios/<int:scenario_id>/decision")
@authenticated
def decide_scenario(scenario_id):
    decision = request.form.get("decision", "")
    reason = request.form.get("reason", "").strip()
    if scenario_id < 1 or decision not in ("approve", "reject") or len(reason) > 1000:
        raise BadRequest()
    if decision == "reject" and not reason:
        raw_offset = request.form.get("offset", "0")
        if not raw_offset.isascii() or not raw_offset.isdigit() or len(raw_offset) > 7:
            raise BadRequest()
        offset = int(raw_offset)
        items, next_offset = api.scenarios(offset)
        if not any(item.get("id") == scenario_id for item in items):
            raise BadRequest()
        return render_template("scenarios.html", scenarios=items, offset=offset, next_offset=next_offset,
                               decision_error_id=scenario_id, decision_reason=reason), 400
    if request.form.get("confirm") != "yes":
        return _scenario_confirmation(scenario_id, decision, reason)
    api.post(f"/api/v1/scenarios/{scenario_id}/decision", {"decision": decision, "reason": reason})
    flash("La décision a été transmise au service de données.")
    return redirect(url_for("web.scenarios"))


def _reconciliation_offset(values):
    offsets = values.getlist("offset")
    if len(offsets) != 1:
        raise BadRequest()
    value = offsets[0]
    if not value.isascii() or not value.isdigit() or len(value) > 7:
        raise BadRequest()
    offset = int(value)
    if str(offset) != value or offset % 100:
        raise BadRequest()
    return offset


def _reconciliation_page(offset):
    items, next_offset = api.scenarios(offset)
    approved = []
    seen = set()
    for item in items:
        if item.get("status") != "approved":
            continue
        scenario_id, name = item.get("id"), item.get("name")
        if (type(scenario_id) is not int or not 0 < scenario_id <= 2147483647
                or not isinstance(name, str) or not name.strip() or scenario_id in seen):
            raise api.APIError(502, "La liste des scénarios approuvés est invalide.")
        seen.add(scenario_id)
        approved.append({"id": scenario_id, "name": name})
    if len(items) > 100 or (next_offset is not None and
                            (type(next_offset) is not int or next_offset != offset + 100
                             or next_offset > 9999999)):
        raise api.APIError(502, "La pagination des scénarios reçue est invalide.")
    return approved, next_offset


def _reconciliation_selection(form):
    offset = _reconciliation_offset(form)
    modes = form.getlist("mode")
    if len(modes) != 1 or modes[0] not in ("scenarios", "base"):
        raise BadRequest()
    raw_ids = form.getlist("scenario_id")
    if len(raw_ids) > 100:
        raise BadRequest()
    try:
        ids = [_positive_id(value) for value in raw_ids]
    except ValueError:
        raise BadRequest() from None
    if (len(set(ids)) != len(ids) or any(str(i) != value for i, value in zip(ids, raw_ids))
            or (modes[0] == "base" and ids) or (modes[0] == "scenarios" and not ids)):
        raise BadRequest()
    return offset, modes[0], sorted(ids)


def _reconciliation_checked_page(offset, ids):
    approved, _ = _reconciliation_page(offset)
    by_id = {item["id"]: item for item in approved}
    if any(scenario_id not in by_id for scenario_id in ids):
        raise api.APIError(409, "La page ou l'état des scénarios a changé. Recommencez votre sélection.")
    return [by_id[scenario_id] for scenario_id in ids]


@bp.get("/reconciliations")
@authenticated
def reconciliations():
    if not request.args:
        offset = 0
    else:
        if set(request.args) != {"offset"}:
            raise BadRequest()
        offset = _reconciliation_offset(request.args)
    approved, next_offset = _reconciliation_page(offset)
    return render_template("reconciliation.html", scenarios=approved, offset=offset,
                           next_offset=next_offset)


@bp.post("/reconciliations/prepare")
@authenticated
def prepare_reconciliation():
    session.pop("pending_reconciliation", None)
    if set(request.form) - {"csrf_token", "offset", "mode", "scenario_id"}:
        raise BadRequest()
    try:
        offset, mode, ids = _reconciliation_selection(request.form)
    except BadRequest:
        return render_template(
            "reconciliation_result.html",
            error="Sélection invalide : choisissez des scénarios approuvés sur cette page, ou explicitement la base seule.",
        ), 400
    selected = _reconciliation_checked_page(offset, ids)
    session["pending_reconciliation"] = {"offset": offset, "mode": mode, "ids": ids,
                                         "selected": selected}
    return render_template("reconciliation_confirm.html", offset=offset, mode=mode,
                           selected=selected)


@bp.post("/reconciliations/confirm")
@authenticated
def confirm_reconciliation():
    pending = session.pop("pending_reconciliation", None)
    if set(request.form) - {"csrf_token", "offset", "mode", "scenario_id", "confirm"}:
        raise BadRequest()
    offset, mode, ids = _reconciliation_selection(request.form)
    if (request.form.getlist("confirm") != ["yes"] or not isinstance(pending, dict)
            or pending.get("offset") != offset or pending.get("mode") != mode
            or pending.get("ids") != ids):
        raise BadRequest()
    selected = _reconciliation_checked_page(offset, ids)
    if selected != pending.get("selected"):
        raise api.APIError(409, "La page ou les noms des scénarios ont changé. Recommencez votre sélection.")
    try:
        result = api.post("/api/v1/reconciliations", {"scenario_ids": ids})
    except api.APIError as error:
        if error.status == 409:
            message = "Publication refusée : scénarios incompatibles ou données modifiées. La publication précédente est conservée."
        elif error.status == 403:
            message = "Publication refusée : le service de données n'autorise pas cette action."
        else:
            if error.status == 401:
                session.clear()
            message = error.message
        return render_template("reconciliation_result.html", error=message), error.status
    result = result.get("reconciliation")
    if (not isinstance(result, dict) or type(result.get("version")) is not int
            or result["version"] < 1 or type(result.get("replayed")) is not bool):
        return render_template(
            "reconciliation_result.html",
            error="La publication a peut-être réussi, mais la réponse est invalide. Vérifiez la projection avant de réessayer.",
        ), 502
    return render_template("reconciliation_result.html", result=result)
