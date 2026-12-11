"""Owner of the reference projection ("baseline") lifecycle.

The baseline of a department is, by construction, the sum of its members' monthly employer costs,
repeated over the projection horizon (see SPECIFICATIONS.md). Every write that changes the roster
must go through `refresh_baselines` so that publication integrity checks keep holding.
"""
from decimal import Decimal

from sqlalchemy import func, select, update

from .models import Baseline, Department, Employee


def department_costs(session):
    rows = session.execute(
        select(Employee.department_id, func.coalesce(func.sum(Employee.monthly_cost), 0))
        .group_by(Employee.department_id)
    ).all()
    return {department_id: Decimal(total) for department_id, total in rows}


def refresh_baselines(session):
    """Align every department's baseline rows with its current roster; return changed department ids."""
    costs = department_costs(session)
    changed = set()
    for department_id in session.scalars(select(Department.id).order_by(Department.id)):
        total = costs.get(department_id, Decimal("0")).quantize(Decimal("0.01"))
        stale = session.scalar(select(func.count()).select_from(Baseline).where(
            Baseline.department_id == department_id, Baseline.amount != total))
        if stale:
            session.execute(update(Baseline).where(
                Baseline.department_id == department_id).values(amount=total))
            changed.add(department_id)
    return changed
