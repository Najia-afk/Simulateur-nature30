"""Single-scenario preview; no publication or scenario combination."""
import calendar
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import select

from .models import Baseline, Employee, Team
from .roster import CHARGES

CENT = Decimal("0.01")
KINDS = {
    "recruitment": "team",
    "retirement": "employee",
    "activity_change": "employee",
    "salary_adjustment": None,
    "temporary_staff": "team",
    "external_service": "team",
}


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def number(value, lower, upper):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("parameters must be decimal strings or integers")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal parameter") from exc
    if not result.is_finite() or result < lower or result > upper or result.as_tuple().exponent < -2:
        raise ValueError("parameter out of range or has more than two decimal places")
    return result


def parse_date(value):
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError()
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError()
        return parsed
    except ValueError as exc:
        raise ValueError("dates must use YYYY-MM-DD") from exc


def projection_period(baseline):
    if not baseline:
        raise ValueError("invalid projection period")
    first = date.fromisoformat(baseline[0].month + "-01")
    last_month = date.fromisoformat(baseline[-1].month + "-01")
    last = last_month.replace(day=calendar.monthrange(last_month.year, last_month.month)[1])
    return first, last


def build_impacts(session, department_id, payload):
    kind = payload.get("kind")
    target_type, target_id = payload.get("target_type"), payload.get("target_id")
    if not isinstance(kind, str) or kind not in KINDS or target_type not in ("employee", "team") or (
        KINDS[kind] and KINDS[kind] != target_type
    ):
        raise ValueError("invalid scenario type or target")
    if type(target_id) is not int or target_id <= 0:
        raise ValueError("invalid target")
    start, end = parse_date(payload.get("start_date")), parse_date(payload.get("end_date"))
    baseline = session.scalars(
        select(Baseline).where(Baseline.department_id == department_id).order_by(Baseline.month)
    ).all()
    if start > end:
        raise ValueError("invalid projection period")
    first, last = projection_period(baseline)
    if start < first or end > last:
        raise ValueError("period outside projection horizon")
    if kind == "retirement" and end != last:
        raise ValueError("retirement must end at the projection horizon")
    if kind == "retirement" and start.day != 1:
        raise ValueError("retirement must start on the first day of a month")

    if target_type == "employee":
        employee = session.get(Employee, target_id)
        if employee is None or employee.department_id != department_id:
            raise ValueError("invalid target")
        employees = [employee]
    else:
        team = session.get(Team, target_id)
        if team is None or team.department_id != department_id:
            raise ValueError("invalid target")
        employees = session.scalars(select(Employee).where(
            Employee.team_id == team.id, Employee.department_id == department_id
        )).all()

    params = payload.get("parameters")
    if not isinstance(params, dict):
        raise ValueError("parameters must be an object")
    required = {
        "recruitment": {"monthly_salary", "etp"},
        "retirement": set(),
        "activity_change": {"etp"},
        "salary_adjustment": {"percent"},
        "temporary_staff": {"monthly_salary", "etp"},
        "external_service": {"monthly_cost"},
    }[kind]
    if set(params) != required:
        raise ValueError("invalid parameters")
    if kind in ("recruitment", "temporary_staff"):
        monthly = money(number(params["monthly_salary"], Decimal("0"), Decimal("1000000"))
                        * number(params["etp"], Decimal("0.01"), Decimal("1")) * CHARGES)
    elif kind == "external_service":
        monthly = number(params["monthly_cost"], Decimal("0"), Decimal("1000000"))
    elif kind == "retirement":
        monthly = -employees[0].monthly_cost
    elif kind == "activity_change":
        new_etp = number(params["etp"], Decimal("0.01"), Decimal("1"))
        employee = employees[0]
        monthly = money(employee.monthly_cost * (new_etp - employee.etp) / employee.etp)
    else:
        percent = number(params["percent"], Decimal("-100"), Decimal("1000"))
        monthly = sum((money(e.monthly_cost * percent / 100) for e in employees), Decimal("0"))

    impacts = {}
    for row in baseline:
        month_start = date.fromisoformat(row.month + "-01")
        days = calendar.monthrange(month_start.year, month_start.month)[1]
        month_end = month_start.replace(day=days)
        overlap = max(0, (min(end, month_end) - max(start, month_start)).days + 1)
        delta = money(monthly * overlap / days)
        if row.amount + delta < 0:
            raise ValueError("scenario would produce a negative total")
        impacts[row.month] = {"nature30": str(delta if kind != "external_service" else Decimal("0.00")),
                              "external": str(delta if kind == "external_service" else Decimal("0.00"))}
    return impacts
