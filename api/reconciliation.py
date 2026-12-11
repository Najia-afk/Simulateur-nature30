import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select, update

from .models import (
    AuditEvent, Baseline, Department, Employee, PublicationState, PublishedProjection,
    ReconciliationRun, ReconciliationScenario, Scenario, Team,
)
from .simulation import build_impacts


class ReconciliationError(Exception):
    def __init__(self, message, conflicts=None):
        super().__init__(message)
        self.message = message
        self.conflicts = conflicts


def _months(first):
    first_date = date.fromisoformat(first + "-01")
    index = first_date.year * 12 + first_date.month - 1
    return [f"{(index + i) // 12:04d}-{(index + i) % 12 + 1:02d}" for i in range(24)]


def valid_horizon(months):
    try:
        return len(months) == 24 and months == _months(months[0])
    except (ValueError, IndexError, TypeError):
        return False


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


def scenario_source_hash(session, department_id):
    baselines = session.scalars(select(Baseline).where(
        Baseline.department_id == department_id).order_by(Baseline.month)).all()
    employees = session.scalars(select(Employee).where(
        Employee.department_id == department_id).order_by(Employee.id)).all()
    teams = session.scalars(select(Team).where(
        Team.department_id == department_id).order_by(Team.id)).all()
    return _digest({
        "calculator": "api-simple-v1",
        "department_id": department_id,
        "baselines": [[b.month, str(b.amount)] for b in baselines],
        "employees": [[e.id, e.team_id, str(e.etp), str(e.monthly_cost)] for e in employees],
        "teams": [t.id for t in teams],
    })


def _collect_inputs(session, scenario_ids):
    departments = session.scalars(select(Department).order_by(Department.id)).all()
    baselines = session.scalars(select(Baseline).order_by(Baseline.department_id, Baseline.month)).all()
    employees = session.scalars(select(Employee).order_by(Employee.id)).all()
    teams = session.scalars(select(Team).order_by(Team.id)).all()
    if not departments:
        raise ReconciliationError("baseline unavailable")
    department_ids = {d.id for d in departments}
    team_departments = {t.id: t.department_id for t in teams}
    if any(t.department_id not in department_ids for t in teams):
        raise ReconciliationError("invalid organization")
    costs = defaultdict(Decimal)
    employee_counts = defaultdict(int)
    for employee in employees:
        if (employee.department_id not in department_ids
                or team_departments.get(employee.team_id) != employee.department_id
                or not Decimal("0") < employee.etp <= Decimal("1") or employee.monthly_cost < 0):
            raise ReconciliationError("invalid organization")
        costs[employee.department_id] += employee.monthly_cost
        employee_counts[employee.department_id] += 1
    by_department = defaultdict(list)
    for row in baselines:
        by_department[row.department_id].append(row)
    expected_months = None
    for department in departments:
        rows = by_department[department.id]
        months = [row.month for row in rows]
        if not valid_horizon(months):
            raise ReconciliationError("invalid baseline horizon") from None
        if expected_months is None:
            expected_months = months
        if months != expected_months or any(row.amount < 0 for row in rows):
            raise ReconciliationError("invalid baseline horizon")
        if not employee_counts[department.id] or any(row.amount != costs[department.id] for row in rows):
            raise ReconciliationError("baseline does not match synthetic employee costs")

    scenarios = session.scalars(select(Scenario).where(
        Scenario.id.in_(scenario_ids)).order_by(Scenario.id)).all()
    if len(scenarios) != len(scenario_ids) or any(
        s.status != "approved" or s.submitted_at is None or s.decided_at is None
        or not s.decided_by or s.decided_by == s.author for s in scenarios
    ):
        raise ReconciliationError("all selected scenarios must exist and be approved")
    source_hashes = {}
    for scenario in scenarios:
        if scenario.department_id not in source_hashes:
            source_hashes[scenario.department_id] = scenario_source_hash(session, scenario.department_id)
        if not scenario.source_hash or source_hashes[scenario.department_id] != scenario.source_hash:
            raise ReconciliationError("scenario source snapshot is missing or has changed")
        payload = {"kind": scenario.kind, "target_type": scenario.target_type,
                   "target_id": scenario.target_id, "start_date": scenario.start_date,
                   "end_date": scenario.end_date, "parameters": scenario.parameters}
        try:
            recalculated = build_impacts(session, scenario.department_id, payload)
        except (ValueError, TypeError, KeyError):
            raise ReconciliationError("scenario inputs are no longer valid") from None
        if recalculated != scenario.impacts:
            raise ReconciliationError("scenario inputs have changed since approval")
    return departments, baselines, employees, scenarios


def _conflicts(scenarios, employees):
    people = {}
    for scenario in scenarios:
        if scenario.kind not in ("retirement", "activity_change", "salary_adjustment"):
            continue
        if scenario.target_type == "employee":
            people[scenario.id] = {scenario.target_id}
        else:
            people[scenario.id] = {e.id for e in employees if e.department_id == scenario.department_id
                                   and e.team_id == scenario.target_id}
    conflicts = []
    for i, first in enumerate(scenarios):
        for second in scenarios[i + 1:]:
            if (first.department_id == second.department_id
                    and people.get(first.id, set()) & people.get(second.id, set())
                    and first.start_date[:7] <= second.end_date[:7]
                    and second.start_date[:7] <= first.end_date[:7]):
                conflicts.append({"scenario_ids": [first.id, second.id],
                                  "code": "overlapping_person_month"})
    return conflicts


def _compose(session, scenario_ids):
    departments, baselines, employees, scenarios = _collect_inputs(session, scenario_ids)
    conflicts = _conflicts(scenarios, employees)
    if conflicts:
        raise ReconciliationError("incompatible scenarios", conflicts)

    etp = defaultdict(Decimal)
    for employee in employees:
        etp[employee.department_id] += employee.etp
    source = {
        "calculator": "api-simple-v1",
        "departments": [[d.id, d.name] for d in departments],
        "baselines": [[b.department_id, b.month, str(b.amount)] for b in baselines],
        "employees": [[e.id, e.department_id, e.team_id, str(e.etp), str(e.monthly_cost)]
                      for e in employees],
        "scenarios": [{"id": s.id, "department_id": s.department_id, "kind": s.kind,
                       "target_type": s.target_type, "target_id": s.target_id,
                       "start_date": s.start_date, "end_date": s.end_date,
                       "parameters": s.parameters, "impacts": s.impacts,
                       "source_hash": s.source_hash, "author": s.author,
                       "decided_by": s.decided_by, "decided_at": s.decided_at.isoformat()}
                      for s in scenarios],
    }
    digest = _digest(source)
    impacts = defaultdict(lambda: [Decimal("0.00"), Decimal("0.00")])
    for scenario in scenarios:
        for month, values in scenario.impacts.items():
            amounts = impacts[(scenario.department_id, month)]
            amounts[0] += Decimal(values["nature30"])
            amounts[1] += Decimal(values["external"])
    names = {department.id: department.name for department in departments}
    expected = []
    for row in baselines:
        nature, external = impacts[(row.department_id, row.month)]
        if row.amount + nature < 0 or external < 0:
            raise ReconciliationError("combined scenario produces a negative amount")
        expected.append((row.department_id, names[row.department_id], row.month, row.amount,
                         etp[row.department_id], nature, external))
    return expected, digest, scenarios


def preview(session, scenario_ids):
    """Calculate a composition without changing publication state or writing an audit event."""
    expected, _digest_value, scenarios = _compose(session, scenario_ids)
    return expected, scenarios


def publish(session, scenario_ids, actor, correlation_id):
    # This row serializes all publishers until commit or rollback.
    locked = session.execute(update(PublicationState).where(
        PublicationState.id == 1).values(version=PublicationState.version + 1))
    if locked.rowcount != 1:
        raise ReconciliationError("publication state unavailable: initialise the database first")
    version = session.scalar(select(PublicationState.version).where(PublicationState.id == 1))
    expected, digest, scenarios = _compose(session, scenario_ids)
    current_id = session.scalar(select(PublicationState.run_id).where(PublicationState.id == 1))
    current = session.get(ReconciliationRun, current_id) if current_id is not None else None
    if (current_id is not None and (current is None or current.version != version - 1)) or (
        current_id is None and version != 1
    ):
        raise RuntimeError("publication state inconsistent")
    if current and current.input_hash == digest:
        published = session.scalars(select(PublishedProjection).where(
            PublishedProjection.run_id == current.id
        ).order_by(PublishedProjection.department_id, PublishedProjection.month)).all()
        stored = [(p.department_id, p.department_name, p.month, p.baseline, p.baseline_etp,
                   p.delta_nature30, p.delta_external) for p in published]
        decisions = session.scalars(select(ReconciliationScenario).where(
            ReconciliationScenario.run_id == current.id
        ).order_by(ReconciliationScenario.scenario_id)).all()
        stored_decisions = [(d.scenario_id, d.author, d.decided_by, d.decided_at) for d in decisions]
        expected_decisions = [(s.id, s.author, s.decided_by, s.decided_at) for s in scenarios]
        if (stored != expected or current.scenario_ids != sorted(scenario_ids)
                or stored_decisions != expected_decisions):
            raise ReconciliationError("published snapshot integrity failure")
        session.execute(update(PublicationState).where(PublicationState.id == 1).values(version=version - 1))
        session.add(AuditEvent(actor=actor, action="reconciliation.replay",
                               target=f"reconciliation:{current.id}", result="success",
                               correlation_id=correlation_id))
        session.commit()
        return current, True

    run = ReconciliationRun(version=version, actor=actor, scenario_ids=sorted(scenario_ids),
                            input_hash=digest)
    session.add(run)
    session.flush()
    for scenario in scenarios:
        session.add(ReconciliationScenario(run_id=run.id, scenario_id=scenario.id,
                                           author=scenario.author, decided_by=scenario.decided_by,
                                           decided_at=scenario.decided_at))
    for department_id, name, month, baseline, baseline_etp, nature, external in expected:
        session.add(PublishedProjection(run_id=run.id, department_id=department_id,
                                        department_name=name, month=month, baseline=baseline,
                                        baseline_etp=baseline_etp, delta_nature30=nature,
                                        delta_external=external))
    session.execute(update(PublicationState).where(PublicationState.id == 1).values(run_id=run.id))
    session.add(AuditEvent(actor=actor, action="reconciliation.publish",
                           target=f"reconciliation:{run.id}", result="success",
                           correlation_id=correlation_id))
    session.commit()
    return run, False
