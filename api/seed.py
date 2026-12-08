from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from .models import Baseline, Department, Employee, Team
from .roster import DEPARTMENTS, department_cost, matricule, monthly_cost


def seed(session, start):
    if start.day != 1:
        raise ValueError("start must be the first day of a month")
    if session.scalar(select(func.count()).select_from(Department)):
        raise ValueError("database already contains departments; seed only an empty database")
    for dept_id, department in enumerate(DEPARTMENTS, 1):
        session.add(Department(id=dept_id, name=department["name"]))
        session.flush()
        total = department_cost(department)
        position = 0
        for team_number, team in enumerate(department["teams"], 1):
            team_id = dept_id * 10 + team_number
            session.add(Team(id=team_id, department_id=dept_id, name=team["name"]))
            session.flush()
            for first, last, birth, title, salary, etp, hired in team["members"]:
                position += 1
                employee_id = dept_id * 100 + position
                session.add(Employee(
                    id=employee_id, department_id=dept_id, team_id=team_id,
                    matricule=matricule(employee_id), first_name=first, last_name=last,
                    birth_date=birth, hire_date=hired, job_title=title, is_manager=position == 1,
                    etp=Decimal(etp), annual_salary=Decimal(salary), monthly_cost=monthly_cost(salary, etp)))
        for offset in range(24):
            index = start.year * 12 + start.month - 1 + offset
            month = date(index // 12, index % 12 + 1, 1).strftime("%Y-%m")
            session.add(Baseline(department_id=dept_id, month=month, amount=total))
