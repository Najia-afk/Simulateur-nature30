import os
import hashlib
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

import click
from flask import Flask, g, jsonify, request
from sqlalchemy import create_engine, event, func, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from werkzeug.exceptions import HTTPException

from .auth import (
    can_manage, can_read, can_submit, make_jwks_client, require_identity, scope, validate_oidc_config,
)
from .baseline import refresh_baselines
from .database import database_url
from .models import (
    AuditEvent, Baseline, Department, Employee, GoldenImportRun, PublicationState, PublishedProjection,
    ReconciliationRun, ReconciliationScenario, Scenario, Team, utcnow,
)
from .permissions import INVARIANTS, PERMISSIONS, ROLES, scope_label
from .reconciliation import (
    ReconciliationError, preview as composed_preview, publish, scenario_source_hash, valid_horizon,
)
from .roster import CHARGES, monthly_cost
from .seed import seed
from .simulation import build_impacts, projection_period

RETIREMENT_AGE = 65


def retirement_date(birth):
    """Day after the end of the month of the 65th birthday (AVS reference age)."""
    born = date.fromisoformat(birth)
    month = born.year * 12 + born.month - 1 + RETIREMENT_AGE * 12 + 1
    return date(month // 12, month % 12 + 1, 1)


def age_on(birth, today):
    born = date.fromisoformat(birth)
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _golden_decimal(value, maximum):
    if not isinstance(value, str) or len(value) > 16 or not re.fullmatch(r"\d{1,9}(?:\.\d{1,2})?", value):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and Decimal("0") <= amount <= maximum else None


def _golden_date(value):
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def serialize(s, db, source_hashes=None):
    department = db.get(Department, s.department_id)
    if s.target_type == "team":
        target = db.get(Team, s.target_id)
        label = f"Équipe {target.name}" if target else None
    else:
        target = db.get(Employee, s.target_id)
        label = f"{target.name} ({target.matricule})" if target else None
    # Source snapshot check, cached per department when serializing a page of scenarios.
    if source_hashes is None:
        source_hashes = {}
    if s.department_id not in source_hashes:
        source_hashes[s.department_id] = scenario_source_hash(db, s.department_id)
    impacts = s.impacts.values() if isinstance(s.impacts, dict) else ()
    impact_total = sum((Decimal(m.get("nature30", "0")) + Decimal(m.get("external", "0")) for m in impacts), Decimal("0"))
    return {
        "id": s.id, "department_id": s.department_id, "department_name": department.name if department else None,
        "name": s.name, "reason": s.reason,
        "kind": s.kind, "target_type": s.target_type, "target_id": s.target_id, "target_label": label,
        "start_date": s.start_date, "end_date": s.end_date, "parameters": s.parameters,
        "impact_total": str(impact_total.quantize(Decimal("0.01"))),
        "impacts": s.impacts if isinstance(s.impacts, dict) else {},
        "stale": not s.source_hash or s.source_hash != source_hashes[s.department_id],
        "status": s.status, "author": s.author, "author_name": s.author_name,
        "created_at": s.created_at.isoformat(),
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "decided_at": s.decided_at.isoformat() if s.decided_at else None,
        "decided_by": s.decided_by, "decided_by_name": s.decided_by_name,
        "decision_reason": s.decision_reason,
    }


def parse_scenario_ids(payload):
    if not isinstance(payload, dict) or set(payload) != {"scenario_ids"}:
        return None, "scenario_ids array required"
    ids = payload["scenario_ids"]
    if (not isinstance(ids, list) or len(ids) > 100
            or any(type(value) is not int or not 0 < value <= 2147483647 for value in ids)
            or len(set(ids)) != len(ids)):
        return None, "invalid scenario_ids"
    return ids, None


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        OIDC_ISSUER=os.environ.get("OIDC_ISSUER"),
        OIDC_AUDIENCE=os.environ.get("OIDC_AUDIENCE"),
        MAX_CONTENT_LENGTH=16384,
    )
    if config:
        app.config.update(config)
    validate_oidc_config(app.config["OIDC_ISSUER"], app.config["OIDC_AUDIENCE"])
    engine = create_engine(database_url(app.config), pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
    app.extensions["engine"] = engine
    app.extensions["db_factory"] = sessionmaker(bind=engine, expire_on_commit=False)
    app.extensions["jwks"] = make_jwks_client(app.config["OIDC_ISSUER"])

    @app.before_request
    def setup():
        g.correlation_id = str(uuid4())
        g.db = app.extensions["db_factory"]()

    @app.teardown_request
    def cleanup(error):
        if "db" in g:
            g.db.close()

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Request-ID"] = g.correlation_id
        return response

    @app.errorhandler(413)
    def oversized(_error):
        return jsonify(error="request too large"), 413

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return jsonify(error=exc.name), exc.code

    @app.errorhandler(Exception)
    def unexpected_error(exc):
        category = "database" if isinstance(exc, SQLAlchemyError) else "application"
        app.logger.error("unhandled_request_error category=%s correlation_id=%s",
                         category, g.get("correlation_id", "unavailable"))
        if "db" in g:
            try:
                g.db.rollback()
            except Exception:
                app.logger.error("database_rollback_failed correlation_id=%s",
                                 g.get("correlation_id", "unavailable"))
        return jsonify(error="internal error"), 500

    def error(message, status):
        return jsonify(error=message), status

    def audit(action, target):
        g.db.add(AuditEvent(actor=g.subject, action=action, target=target,
                            result="success", correlation_id=g.correlation_id))

    def scoped_scenario(scenario_id):
        if not 0 < scenario_id <= 2147483647:
            return None
        scenario = g.db.get(Scenario, scenario_id)
        if not scenario or not can_read(scenario.department_id):
            return None
        return scenario

    def positive_id(value):
        if not isinstance(value, str) or not value.isascii() or not value.isdigit() or len(value) > 10:
            return None
        result = int(value)
        return result if 0 < result <= 2147483647 else None

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/ready")
    def ready():
        """Readiness: the database must answer; liveness stays on /health."""
        try:
            g.db.execute(select(1)).scalar_one()
        except SQLAlchemyError:
            app.logger.error("readiness_database_unavailable correlation_id=%s", g.correlation_id)
            return jsonify(status="unavailable"), 503
        return jsonify(status="ready")

    @app.post("/api/v1/identity/simulations")
    @require_identity
    def record_simulation():
        """Durable audit of the demo account switcher, written under the administrator's own identity."""
        if scope("identity:simulate") is None:
            return error("forbidden", 403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"action", "persona"}:
            return error("action and persona required", 400)
        action, persona = payload["action"], payload["persona"]
        if (action not in ("start", "end") or not isinstance(persona, str)
                or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", persona)):
            return error("invalid simulation event", 400)
        audit("identity.simulate" if action == "start" else "identity.restore", f"persona:{persona}")
        g.db.commit()
        return jsonify(status="recorded", action=action, persona=persona), 201

    @app.get("/api/v1/departments")
    @require_identity
    def departments():
        granted = scope("projection:read")
        if granted is None:
            return error("forbidden", 403)
        query = select(Department).order_by(Department.id)
        if granted != "all":
            query = query.where(Department.id == g.department_id)
        return jsonify(departments=[{"id": d.id, "name": d.name} for d in g.db.scalars(query)])

    @app.get("/api/v1/projections")
    @require_identity
    def projections():
        department_id = positive_id(request.args.get("department_id"))
        if department_id is None:
            return error("invalid department_id", 400)
        if not can_read(department_id):
            return error("forbidden", 403)
        department = g.db.get(Department, department_id)
        if not department:
            return error("not found", 404)
        if "scenario_id" in request.args and "run_id" in request.args:
            return error("scenario_id and run_id are mutually exclusive", 400)
        scenario = None
        if "scenario_id" in request.args:
            scenario_id = positive_id(request.args.get("scenario_id"))
            if scenario_id is None:
                return error("invalid scenario_id", 400)
            scenario = scoped_scenario(scenario_id)
            if not scenario or scenario.department_id != department_id:
                return error("not found", 404)
            if not scenario.source_hash or scenario.source_hash != scenario_source_hash(g.db, department_id):
                return error("scenario source snapshot is missing or has changed", 409)
        run = None
        if scenario is None:
            if "run_id" in request.args:
                run_id = positive_id(request.args.get("run_id"))
                if run_id is None:
                    return error("invalid run_id", 400)
                run = g.db.get(ReconciliationRun, run_id)
                if not run:
                    return error("not found", 404)
            else:
                state = g.db.get(PublicationState, 1)
                if state and state.run_id is not None:
                    run = g.db.get(ReconciliationRun, state.run_id)
                    if not run:
                        raise RuntimeError("published run missing")
        months = []
        department_name = department.name
        if run:
            rows = g.db.scalars(select(PublishedProjection).where(
                PublishedProjection.run_id == run.id,
                PublishedProjection.department_id == department_id
            ).order_by(PublishedProjection.month)).all()
            if (not valid_horizon([row.month for row in rows])
                    or len({row.department_name for row in rows}) != 1):
                raise RuntimeError("incomplete published projection")
            department_name = rows[0].department_name
            for row in rows:
                delta = row.delta_nature30 + row.delta_external
                months.append({"month": row.month, "baseline": str(row.baseline),
                               "scenario": str(row.baseline + delta), "delta": str(delta),
                               "baseline_etp": str(row.baseline_etp),
                               "baseline_nature30": str(row.baseline), "baseline_external": "0.00",
                               "delta_nature30": str(row.delta_nature30),
                               "delta_external": str(row.delta_external)})
        else:
            baseline_etp = g.db.scalar(select(func.sum(Employee.etp)).where(
                Employee.department_id == department_id)) or Decimal("0")
            for row in g.db.scalars(select(Baseline).where(
                Baseline.department_id == department_id).order_by(Baseline.month)):
                impact = scenario.impacts.get(row.month, {}) if scenario else {}
                nature = Decimal(impact.get("nature30", "0"))
                external = Decimal(impact.get("external", "0"))
                delta = nature + external
                months.append({"month": row.month, "baseline": str(row.amount),
                               "scenario": str(row.amount + delta), "delta": str(delta),
                               "baseline_etp": str(baseline_etp),
                               "baseline_nature30": str(row.amount), "baseline_external": "0.00",
                               "delta_nature30": str(nature), "delta_external": str(external)})
        publication = None
        if run:
            current_baseline = {row.month: row.amount for row in g.db.scalars(select(Baseline).where(
                Baseline.department_id == department_id))}
            publication = {"id": run.id, "version": run.version, "created_at": run.created_at.isoformat(),
                           # False when the roster changed (e.g. a Golden import) since this publication.
                           "baseline_current": all(current_baseline.get(row.month) == row.baseline for row in rows)}
        return jsonify(department={"id": department.id, "name": department_name},
                       months=months, publication=publication, charges_coefficient=str(CHARGES))

    @app.post("/api/v1/reconciliations/preview")
    @require_identity
    def reconciliation_preview():
        if scope("reconciliation:publish") is None:
            return error("forbidden", 403)
        ids, message = parse_scenario_ids(request.get_json(silent=True))
        if message:
            return error(message, 400)
        try:
            rows, scenarios = composed_preview(g.db, ids)
        except ReconciliationError as exc:
            body = {"error": exc.message}
            if exc.conflicts:
                body["conflicts"] = exc.conflicts
            return jsonify(body), 409
        projections = {}
        for department_id, name, month, baseline, etp, nature, external in rows:
            projection = projections.setdefault(
                department_id, {"department": {"id": department_id, "name": name}, "months": []}
            )
            delta = nature + external
            projection["months"].append({
                "month": month,
                "baseline": str(baseline),
                "scenario": str(baseline + delta),
                "delta": str(delta),
                "baseline_etp": str(etp),
                "baseline_nature30": str(baseline),
                "baseline_external": "0.00",
                "delta_nature30": str(nature),
                "delta_external": str(external),
            })
        department_names = {department.id: department.name for department in g.db.scalars(
            select(Department).order_by(Department.id)
        )}
        selected = [{"id": item.id, "name": item.name, "department_id": item.department_id,
                     "department_name": department_names[item.department_id]}
                    for item in scenarios]
        return jsonify(scenario_ids=sorted(ids), scenarios=selected,
                       projections=list(projections.values()),
                       charges_coefficient=str(CHARGES))

    @app.post("/api/v1/reconciliations")
    @require_identity
    def reconcile():
        if scope("reconciliation:publish") is None:
            return error("forbidden", 403)
        ids, message = parse_scenario_ids(request.get_json(silent=True))
        if message:
            return error(message, 400)
        try:
            run, replayed = publish(g.db, ids, g.subject, g.correlation_id)
        except ReconciliationError as exc:
            g.db.rollback()
            body = {"error": exc.message}
            if exc.conflicts:
                body["conflicts"] = exc.conflicts
            return jsonify(body), 409
        return jsonify(reconciliation={"id": run.id, "version": run.version,
                                       "created_at": run.created_at.isoformat(),
                                       "scenario_ids": run.scenario_ids,
                                       "input_hash": run.input_hash, "replayed": replayed}), 200 if replayed else 201

    @app.get("/api/v1/reconciliations/<int:run_id>")
    @require_identity
    def reconciliation(run_id):
        if scope("reconciliation:read") is None:
            return error("forbidden", 403)
        if not 0 < run_id <= 2147483647:
            return error("not found", 404)
        run = g.db.get(ReconciliationRun, run_id)
        if not run:
            return error("not found", 404)
        decisions = g.db.scalars(select(ReconciliationScenario).where(
            ReconciliationScenario.run_id == run.id).order_by(ReconciliationScenario.scenario_id)).all()
        return jsonify(reconciliation={"id": run.id, "version": run.version,
                                       "created_at": run.created_at.isoformat(),
                                       "scenario_ids": run.scenario_ids, "actor": run.actor,
                                       "input_hash": run.input_hash,
                                       "decisions": [{"scenario_id": d.scenario_id, "author": d.author,
                                                      "decided_by": d.decided_by,
                                                      "decided_at": d.decided_at.isoformat()}
                                                     for d in decisions]})

    @app.get("/api/v1/reconciliations")
    @require_identity
    def reconciliation_history():
        if scope("reconciliation:read") is None:
            return error("forbidden", 403)
        limit = positive_id(request.args.get("limit", "100"))
        raw_offset = request.args.get("offset", "0")
        if (limit is None or limit > 100 or not raw_offset.isascii() or not raw_offset.isdigit()
                or len(raw_offset) > 7):
            return error("invalid pagination", 400)
        offset = int(raw_offset)
        rows = g.db.scalars(select(ReconciliationRun).order_by(
            ReconciliationRun.version.desc()).offset(offset).limit(limit + 1)).all()
        return jsonify(reconciliations=[{"id": r.id, "version": r.version,
                                        "created_at": r.created_at.isoformat(),
                                        "scenario_ids": r.scenario_ids} for r in rows[:limit]],
                       next_offset=offset + limit if len(rows) > limit else None)

    @app.get("/api/v1/targets")
    @require_identity
    def targets():
        department_id = positive_id(request.args.get("department_id"))
        if department_id is None:
            return error("invalid department_id", 400)
        if not can_read(department_id):
            return error("forbidden", 403)
        if not g.db.get(Department, department_id):
            return error("not found", 404)
        teams = g.db.scalars(select(Team).where(Team.department_id == department_id).order_by(Team.id))
        employees = g.db.scalars(select(Employee).where(
            Employee.department_id == department_id).order_by(Employee.id))
        baseline = g.db.scalars(select(Baseline).where(
            Baseline.department_id == department_id).order_by(Baseline.month)).all()
        try:
            first, last = projection_period(baseline)
        except ValueError:
            return error("projection horizon unavailable", 409)
        today = utcnow().date()
        return jsonify(teams=[{"id": t.id, "name": t.name} for t in teams],
                       employees=[{"id": e.id, "name": e.name, "team_id": e.team_id,
                                   "matricule": e.matricule, "job_title": e.job_title,
                                   "etp": str(e.etp), "age": age_on(e.birth_date, today),
                                   "retirement_date": retirement_date(e.birth_date).isoformat()}
                                  for e in employees],
                       horizon={"start": first.isoformat(), "end": last.isoformat()})

    @app.get("/api/v1/me")
    @require_identity
    def me():
        department = g.db.get(Department, g.department_id) if g.department_id else None
        permissions = []
        for key, label in PERMISSIONS.items():
            granted = scope(key)
            if granted:
                permissions.append({"key": key, "label": label, "scope": granted,
                                    "scope_label": scope_label(key, granted)})
        known = [role for role in ROLES if role in g.roles]
        return jsonify(
            subject=g.subject, username=g.username, name=g.display_name,
            roles=[{"key": role, "label": ROLES[role]["label"]} for role in known],
            department={"id": department.id, "name": department.name} if department else None,
            permissions=permissions)

    @app.get("/api/v1/roles")
    @require_identity
    def roles_catalog():
        return jsonify(
            permissions=[{"key": key, "label": label} for key, label in PERMISSIONS.items()],
            roles=[{"key": key, "label": role["label"],
                    "grants": [{"permission": permission, "scope": granted,
                                "scope_label": scope_label(permission, granted)}
                               for permission, granted in role["grants"].items()]}
                   for key, role in ROLES.items()],
            rules=list(INVARIANTS))

    @app.get("/api/v1/employees")
    @require_identity
    def employees():
        if (set(request.args) - {"department_id", "limit", "offset", "search", "retiring"}
                or any(len(request.args.getlist(name)) != 1 for name in request.args)):
            return error("invalid employee query", 400)
        department_id = positive_id(request.args.get("department_id"))
        if department_id is None:
            return error("invalid department_id", 400)
        if not can_read(department_id):
            return error("forbidden", 403)
        department = g.db.get(Department, department_id)
        if not department:
            return error("not found", 404)
        raw_limit = request.args.get("limit", "50")
        raw_offset = request.args.get("offset", "0")
        if (not raw_limit.isascii() or not raw_limit.isdigit() or len(raw_limit) > 3
                or str(int(raw_limit)) != raw_limit or not 1 <= int(raw_limit) <= 100
                or not raw_offset.isascii() or not raw_offset.isdigit() or len(raw_offset) > 7
                or str(int(raw_offset)) != raw_offset or int(raw_offset) > 9999999):
            return error("invalid pagination", 400)
        limit, offset = int(raw_limit), int(raw_offset)
        search = request.args.get("search", "").strip()
        if len(search) > 100 or any(ord(char) < 32 for char in search):
            return error("invalid search", 400)
        raw_retiring = request.args.get("retiring")
        if raw_retiring not in (None, "1"):
            return error("invalid retirement filter", 400)
        retiring_only = raw_retiring == "1"
        with_pay = scope("salary:read") is not None
        today = utcnow().date()
        retirement_limit = today + timedelta(days=731)
        retirement_month_index = retirement_limit.year * 12 + retirement_limit.month - 1
        eligible_birth_month = retirement_month_index - RETIREMENT_AGE * 12
        retiring_birth_cutoff = date(
            eligible_birth_month // 12, eligible_birth_month % 12 + 1, 1
        ).isoformat()
        employee_query = select(Employee).where(Employee.department_id == department_id)
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            employee_query = employee_query.where(or_(
                Employee.first_name.ilike(pattern, escape="\\"),
                Employee.last_name.ilike(pattern, escape="\\"),
                Employee.matricule.ilike(pattern, escape="\\"),
                Employee.job_title.ilike(pattern, escape="\\"),
            ))
        if retiring_only:
            employee_query = employee_query.where(Employee.birth_date < retiring_birth_cutoff)
        filtered_total = g.db.scalar(
            select(func.count()).select_from(employee_query.subquery())
        )
        rows = g.db.scalars(employee_query.order_by(Employee.id).offset(offset).limit(limit)).all()

        team_rows = g.db.execute(
            select(
                Team.id, Team.name, func.count(Employee.id),
                func.coalesce(func.sum(Employee.etp), 0),
                func.coalesce(func.sum(Employee.monthly_cost), 0),
            )
            .outerjoin(Employee, (Employee.team_id == Team.id)
                       & (Employee.department_id == department_id))
            .where(Team.department_id == department_id)
            .group_by(Team.id, Team.name)
            .order_by(Team.id)
        ).all()
        members_by_team = {}
        for employee in rows:
            employee_retirement_date = retirement_date(employee.birth_date)
            item = {"id": employee.id, "matricule": employee.matricule,
                    "first_name": employee.first_name, "last_name": employee.last_name,
                    "job_title": employee.job_title, "is_manager": employee.is_manager,
                    "etp": str(employee.etp), "age": age_on(employee.birth_date, today),
                    "hire_date": employee.hire_date,
                    "retirement_date": employee_retirement_date.isoformat(),
                    "retiring": employee_retirement_date <= retirement_limit}
            if with_pay:
                item.update(annual_salary=str(employee.annual_salary),
                            monthly_cost=str(employee.monthly_cost))
            members_by_team.setdefault(employee.team_id, []).append(item)

        result = []
        for team_id, team_name, headcount, etp, monthly_cost in team_rows:
            members = members_by_team.get(team_id, [])
            if not members:
                continue
            entry = {"id": team_id, "name": team_name, "headcount": headcount,
                     "etp": str(etp), "members": members}
            if with_pay:
                entry["monthly_cost"] = str(monthly_cost)
            result.append(entry)

        totals_query = select(
            func.count(Employee.id), func.coalesce(func.sum(Employee.etp), 0)
        )
        if with_pay:
            totals_query = select(
                func.count(Employee.id), func.coalesce(func.sum(Employee.etp), 0),
                func.coalesce(func.sum(Employee.monthly_cost), 0),
            )
        totals_row = g.db.execute(
            totals_query.where(Employee.department_id == department_id)
        ).one()
        # Department retirement totals are independent of page and active filters.
        retiring_query = select(func.count(Employee.id))
        if with_pay:
            retiring_query = select(
                func.count(Employee.id),
                func.coalesce(func.sum(Employee.monthly_cost * 12), 0),
            )
        retiring_row = g.db.execute(retiring_query.where(
            Employee.department_id == department_id,
            Employee.birth_date < retiring_birth_cutoff,
        )).one()

        totals = {"people": totals_row[0], "etp": str(totals_row[1]),
                  "retiring_people": retiring_row[0]}
        if with_pay:
            totals.update(cost=str(totals_row[2]), retiring_cost=str(retiring_row[1]))
        next_offset = offset + limit if offset + limit < filtered_total else None
        previous_offset = max(offset - limit, 0) if offset else None
        pagination = {"limit": limit, "offset": offset, "total": filtered_total,
                      "next_offset": next_offset, "previous_offset": previous_offset}
        return jsonify(department={"id": department.id, "name": department.name},
                       charges_coefficient=str(CHARGES), salary_visible=with_pay, teams=result,
                       totals=totals, pagination=pagination,
                       filters={"search": search, "retiring": retiring_only})

    @app.post("/api/v1/roster/import")
    @require_identity
    def import_golden_roster():
        if scope("roster:import") is None:
            return error("forbidden", 403)
        request.max_content_length = 8 * 1024 * 1024
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {
            "schema_version", "run_id", "source_hash", "employees"
        }:
            return error("invalid Golden import payload", 400)
        run_id = payload["run_id"]
        if (type(payload["schema_version"]) is not int or payload["schema_version"] != 1
                or not isinstance(run_id, str) or len(run_id) != 36):
            return error("invalid Golden import metadata", 400)
        try:
            if str(UUID(run_id)) != run_id:
                raise ValueError()
        except ValueError:
            return error("invalid Golden import metadata", 400)
        source_hash = payload["source_hash"]
        if not isinstance(source_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", source_hash):
            return error("invalid Golden source hash", 400)
        rows = payload["employees"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
            return error("employees must contain 1 to 10000 records", 400)

        canonical_rows = []
        seen_ids = set()
        required_fields = {
            "matricule", "first_name", "last_name", "department", "team",
            "birth_date", "hire_date", "job_title", "is_manager", "etp", "annual_salary",
        }
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) != required_fields:
                return error(f"invalid employee fields at index {index}", 400)
            matricule = row["matricule"]
            if (not isinstance(matricule, str)
                    or not re.fullmatch(r"(?:DEMO|SYN)-[0-9]{4,6}", matricule)
                    or matricule in seen_ids):
                return error(f"invalid synthetic employee key at index {index}", 400)
            seen_ids.add(matricule)
            for field, limit in (("first_name", 60), ("last_name", 60), ("department", 100),
                                 ("team", 100), ("job_title", 100)):
                value = row[field]
                if (not isinstance(value, str) or not value.strip() or len(value) > limit
                        or any(ord(char) < 32 for char in value)):
                    return error(f"invalid {field} at index {index}", 400)
            if type(row["is_manager"]) is not bool:
                return error(f"invalid manager flag at index {index}", 400)
            birth_date, hire_date = _golden_date(row["birth_date"]), _golden_date(row["hire_date"])
            etp = _golden_decimal(row["etp"], Decimal("1.00"))
            salary = _golden_decimal(row["annual_salary"], Decimal("500000.00"))
            if not birth_date or not hire_date or hire_date < birth_date or etp is None or etp <= 0 or salary is None:
                return error(f"invalid employment values at index {index}", 400)
            canonical_rows.append({
                "matricule": matricule,
                "first_name": row["first_name"].strip(),
                "last_name": row["last_name"].strip(),
                "department": row["department"].strip(),
                "team": row["team"].strip(),
                "birth_date": birth_date,
                "hire_date": hire_date,
                "job_title": row["job_title"].strip(),
                "is_manager": row["is_manager"],
                "etp": etp.quantize(Decimal("0.01")),
                "annual_salary": salary.quantize(Decimal("0.01")),
            })

        content_hash = hashlib.sha256(json.dumps(
            canonical_rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            default=str,
        ).encode("utf-8")).hexdigest()
        prior_run = g.db.scalar(
            select(GoldenImportRun).where(GoldenImportRun.run_id == run_id)
        )
        if prior_run:
            if prior_run.content_hash != content_hash or prior_run.imported_count != len(canonical_rows):
                return error("run_id was already used for different content", 409)
            return jsonify(status="already_imported", run_id=run_id,
                           imported_count=prior_run.imported_count), 200

        department_rows = g.db.execute(select(Department.id, Department.name)).all()
        departments = {name: department_id for department_id, name in department_rows}
        teams = {
            (department_name, team_name): team_id
            for team_id, department_name, team_name in g.db.execute(
                select(Team.id, Department.name, Team.name).join(
                    Department, Team.department_id == Department.id
                )
            ).all()
        }
        for index, row in enumerate(canonical_rows):
            if row["department"] not in departments or (row["department"], row["team"]) not in teams:
                return error(f"unknown department or team at index {index}", 400)

        keys = list(seen_ids)
        existing = []
        for start in range(0, len(keys), 500):
            existing.extend(g.db.scalars(select(Employee).where(
                Employee.matricule.in_(keys[start:start + 500])
            )).all())
        employees_by_key = {employee.matricule: employee for employee in existing}
        for row in canonical_rows:
            employee = employees_by_key.get(row["matricule"])
            if employee is None:
                employee = Employee(matricule=row["matricule"])
                g.db.add(employee)
            employee.department_id = departments[row["department"]]
            employee.team_id = teams[(row["department"], row["team"])]
            employee.first_name = row["first_name"]
            employee.last_name = row["last_name"]
            employee.birth_date = row["birth_date"]
            employee.hire_date = row["hire_date"]
            employee.job_title = row["job_title"]
            employee.is_manager = row["is_manager"]
            employee.etp = row["etp"]
            employee.annual_salary = row["annual_salary"]
            employee.monthly_cost = monthly_cost(row["annual_salary"], row["etp"])
        g.db.flush()
        refreshed = refresh_baselines(g.db)
        g.db.add(GoldenImportRun(
            run_id=run_id, content_hash=content_hash, source_hash=source_hash,
            imported_count=len(canonical_rows), actor=g.subject,
        ))
        audit("roster.import", f"golden-run:{run_id}")
        for department_id in refreshed:
            audit("baseline.refresh", f"department:{department_id} golden-run:{run_id}")
        try:
            g.db.commit()
        except IntegrityError:
            g.db.rollback()
            prior_run = g.db.scalar(
                select(GoldenImportRun).where(GoldenImportRun.run_id == run_id)
            )
            if prior_run and prior_run.content_hash == content_hash:
                return jsonify(status="already_imported", run_id=run_id,
                               imported_count=prior_run.imported_count), 200
            raise
        return jsonify(status="imported", run_id=run_id,
                       imported_count=len(canonical_rows),
                       refreshed_departments=sorted(refreshed)), 201

    @app.get("/api/v1/scenarios")
    @require_identity
    def scenarios():
        granted = scope("projection:read")
        if granted is None:
            return error("forbidden", 403)
        query = select(Scenario).order_by(Scenario.id)
        if granted != "all":
            query = query.where(Scenario.department_id == g.department_id)
        if "department_id" in request.args:
            department_id = positive_id(request.args.get("department_id"))
            if department_id is None:
                return error("invalid department_id", 400)
            if not can_read(department_id):
                return error("forbidden", 403)
            query = query.where(Scenario.department_id == department_id)
        limit = positive_id(request.args.get("limit", "100"))
        raw_offset = request.args.get("offset", "0")
        if (limit is None or limit > 100 or not raw_offset.isascii() or not raw_offset.isdigit()
                or len(raw_offset) > 7):
            return error("invalid pagination", 400)
        offset = int(raw_offset)
        rows = g.db.scalars(query.offset(offset).limit(limit + 1)).all()
        hashes = {}
        return jsonify(scenarios=[serialize(s, g.db, hashes) for s in rows[:limit]],
                       next_offset=offset + limit if len(rows) > limit else None)

    @app.get("/api/v1/scenarios/<int:scenario_id>")
    @require_identity
    def scenario_detail(scenario_id):
        scenario = scoped_scenario(scenario_id)
        if not scenario:
            return error("not found", 404)
        return jsonify(scenario=serialize(scenario, g.db))

    @app.post("/api/v1/scenarios")
    @require_identity
    def create_scenario():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return error("JSON object required", 400)
        allowed = {"department_id", "name", "reason", "kind", "target_type", "target_id",
                   "start_date", "end_date", "parameters"}
        if set(payload) != allowed:
            return error("invalid fields", 400)
        department_id = payload["department_id"]
        if type(department_id) is not int or not 0 < department_id <= 2147483647:
            return error("invalid department_id", 400)
        if not can_manage(department_id):
            return error("forbidden", 403)
        for key, limit in (("name", 120), ("reason", 1000)):
            if not isinstance(payload[key], str) or not payload[key].strip() or len(payload[key]) > limit:
                return error(f"invalid {key}", 400)
        try:
            impacts = build_impacts(g.db, department_id, payload)
        except ValueError as exc:
            return error(str(exc), 400)
        scenario = Scenario(department_id=department_id, name=payload["name"].strip(),
                            reason=payload["reason"].strip(), kind=payload["kind"],
                            target_type=payload["target_type"], target_id=payload["target_id"],
                            start_date=payload["start_date"], end_date=payload["end_date"],
                            parameters=payload["parameters"], impacts=impacts,
                            source_hash=scenario_source_hash(g.db, department_id),
                            status="draft", author=g.subject, author_name=g.display_name)
        g.db.add(scenario)
        g.db.flush()
        audit("scenario.create", f"scenario:{scenario.id}")
        g.db.commit()
        return jsonify(scenario=serialize(scenario, g.db)), 201

    @app.post("/api/v1/scenarios/<int:scenario_id>/submit")
    @require_identity
    def submit(scenario_id):
        scenario = scoped_scenario(scenario_id)
        if not scenario:
            return error("not found", 404)
        if not can_submit(scenario.department_id) or scenario.author != g.subject:
            return error("forbidden", 403)
        result = g.db.execute(update(Scenario).where(
            Scenario.id == scenario_id, Scenario.status == "draft"
        ).values(status="submitted", submitted_at=utcnow()))
        if result.rowcount != 1:
            g.db.rollback()
            return error("invalid transition", 409)
        audit("scenario.submit", f"scenario:{scenario_id}")
        g.db.commit()
        g.db.refresh(scenario)
        return jsonify(scenario=serialize(scenario, g.db))

    @app.post("/api/v1/scenarios/<int:scenario_id>/decision")
    @require_identity
    def decision(scenario_id):
        scenario = scoped_scenario(scenario_id)
        if not scenario:
            return error("not found", 404)
        if scope("scenario:decide") is None or scenario.author == g.subject:
            return error("forbidden", 403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"decision", "reason"}:
            return error("decision and reason required", 400)
        reason = payload["reason"]
        if payload["decision"] not in ("approve", "reject") or not isinstance(reason, str) or (
            len(reason) > 1000 or (payload["decision"] == "reject" and not reason.strip())
        ):
            return error("invalid decision or reason", 400)
        if payload["decision"] == "approve" and (
            not scenario.source_hash
            or scenario.source_hash != scenario_source_hash(g.db, scenario.department_id)
        ):
            return error("scenario source snapshot is missing or has changed", 409)
        status = "approved" if payload["decision"] == "approve" else "rejected"
        result = g.db.execute(update(Scenario).where(
            Scenario.id == scenario_id, Scenario.status == "submitted"
        ).values(status=status, decided_at=utcnow(), decided_by=g.subject, decided_by_name=g.display_name,
                 decision_reason=reason.strip()))
        if result.rowcount != 1:
            g.db.rollback()
            return error("invalid transition", 409)
        audit("scenario." + status, f"scenario:{scenario_id}")
        g.db.commit()
        g.db.refresh(scenario)
        return jsonify(scenario=serialize(scenario, g.db))

    @app.cli.command("init-demo")
    @click.option("--start", required=True, help="First month, YYYY-MM")
    @click.option("--if-empty", is_flag=True, help="Do nothing when data already exists")
    def init_demo(start, if_empty):
        try:
            first = date.fromisoformat(start + "-01")
            if first.strftime("%Y-%m") != start:
                raise ValueError()
        except ValueError as exc:
            raise click.BadParameter("use YYYY-MM") from exc
        with app.extensions["db_factory"].begin() as session:
            if if_empty and session.scalar(select(func.count()).select_from(Department)):
                click.echo("Data already present; nothing to do.")
                return
            seed(session, first)
        click.echo("Synthetic data created.")

    return app
