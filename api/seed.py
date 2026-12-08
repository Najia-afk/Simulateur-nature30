from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from .models import Baseline, Department, Employee, Team


def seed(session, start):
    if start.day != 1:
        raise ValueError("start must be the first day of a month")
    if session.scalar(select(func.count()).select_from(Department)):
        raise ValueError("database already contains departments; seed only an empty database")
    for dept_id, name in enumerate(("Finance", "RH", "IT"), 1):
        session.add(Department(id=dept_id, name=name))
        session.flush()
        for n in range(1, 4):
            session.add(Team(id=dept_id * 10 + n, department_id=dept_id, name=f"Équipe {n}"))
        session.flush()
        total = Decimal("0")
        for i in range(1, 20):
            cost = Decimal(6500 + dept_id * 200 + i * 75).quantize(Decimal("0.01"))
            total += cost
            session.add(Employee(id=dept_id * 100 + i, department_id=dept_id,
                                 team_id=dept_id * 10 + ((i - 1) % 3) + 1,
                                 name=f"Fictif {dept_id}-{i:02}", is_manager=i == 1,
                                 etp=Decimal("1.00"), monthly_cost=cost))
        for offset in range(24):
            index = start.year * 12 + start.month - 1 + offset
            month = date(index // 12, index % 12 + 1, 1).strftime("%Y-%m")
            session.add(Baseline(department_id=dept_id, month=month, amount=total))
