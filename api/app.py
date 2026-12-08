import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import click
from flask import Flask, g, jsonify, request
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from werkzeug.exceptions import HTTPException

from .auth import (
    can_manage, can_read, can_submit, make_jwks_client, require_identity, scope, validate_oidc_config,
)
from .database import database_url
from .models import (
    AuditEvent, Baseline, Department, Employee, PublicationState, PublishedProjection,
    ReconciliationRun, ReconciliationScenario, Scenario, Team, utcnow,
)
from .permissions import INVARIANTS, PERMISSIONS, ROLES, scope_label
from .reconciliation import ReconciliationError, publish, scenario_source_hash, valid_horizon
from .roster import CHARGES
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


def serialize(s, db):
    department = db.get(Department, s.department_id)
    if s.target_type == "team":
        target = db.get(Team, s.target_id)
        label = f"Équipe {target.name}" if target else None
    else:
        target = db.get(Employee, s.target_id)
        label = f"{target.name} ({target.matricule})" if target else None
    return {
        "id": s.id, "department_id": s.department_id, "department_name": department.name if department else None,
        "name": s.name, "reason": s.reason,
        "kind": s.kind, "target_type": s.target_type, "target_id": s.target_id, "target_label": label,
        "start_date": s.start_date, "end_date": s.end_date, "parameters": s.parameters,
        "status": s.status, "author": s.author, "author_name": s.author_name,
        "created_at": s.created_at.isoformat(),
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "decided_at": s.decided_at.isoformat() if s.decided_at else None,
        "decided_by": s.decided_by, "decided_by_name": s.decided_by_name,
        "decision_reason": s.decision_reason,
    }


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
        publication = ({"id": run.id, "version": run.version, "created_at": run.created_at.isoformat()}
                       if run else None)
        return jsonify(department={"id": department.id, "name": department_name},
                       months=months, publication=publication, charges_coefficient=str(CHARGES))

    @app.post("/api/v1/reconciliations")
    @require_identity
    def reconcile():
        if scope("reconciliation:publish") is None:
            return error("forbidden", 403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"scenario_ids"}:
            return error("scenario_ids array required", 400)
        ids = payload["scenario_ids"]
        if (not isinstance(ids, list) or len(ids) > 100 or
                any(type(i) is not int or not 0 < i <= 2147483647 for i in ids) or
                len(set(ids)) != len(ids)):
            return error("invalid scenario_ids", 400)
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
        department_id = positive_id(request.args.get("department_id"))
        if department_id is None:
            return error("invalid department_id", 400)
        if not can_read(department_id):
            return error("forbidden", 403)
        department = g.db.get(Department, department_id)
        if not department:
            return error("not found", 404)
        with_pay = scope("salary:read") is not None
        today = utcnow().date()
        teams = g.db.scalars(select(Team).where(Team.department_id == department_id).order_by(Team.id)).all()
        rows = g.db.scalars(select(Employee).where(
            Employee.department_id == department_id).order_by(Employee.id)).all()
        result = []
        for team in teams:
            members = []
            for e in (e for e in rows if e.team_id == team.id):
                item = {"id": e.id, "matricule": e.matricule, "first_name": e.first_name,
                        "last_name": e.last_name, "job_title": e.job_title, "is_manager": e.is_manager,
                        "etp": str(e.etp), "age": age_on(e.birth_date, today), "hire_date": e.hire_date,
                        "retirement_date": retirement_date(e.birth_date).isoformat()}
                if with_pay:
                    item.update(annual_salary=str(e.annual_salary), monthly_cost=str(e.monthly_cost))
                members.append(item)
            entry = {"id": team.id, "name": team.name, "headcount": len(members),
                     "etp": str(sum((Decimal(m["etp"]) for m in members), Decimal("0"))), "members": members}
            if with_pay:
                entry["monthly_cost"] = str(sum((Decimal(m["monthly_cost"]) for m in members), Decimal("0")))
            result.append(entry)
        return jsonify(department={"id": department.id, "name": department.name},
                       charges_coefficient=str(CHARGES), salary_visible=with_pay, teams=result)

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
        return jsonify(scenarios=[serialize(s, g.db) for s in rows[:limit]],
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
