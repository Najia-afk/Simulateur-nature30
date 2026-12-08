"""Deterministic synthetic roster of Helvetia Horizon (fictitious people, no real data).

Member tuple: first name, last name, birth date, job title, gross annual salary at 100 %
(13 monthly payments, CHF), activity rate (ETP), hire date. The first member of each
department's first team is the department head.
"""
from decimal import Decimal, ROUND_HALF_UP

CHARGES = Decimal("1.20")  # fictitious employer-charges coefficient (AVS/AI/APG, AC, LPP, LAA, allocations)

DEPARTMENTS = (
    {"name": "Finance", "teams": (
        {"name": "Comptabilité", "members": (
            ("Isabelle", "Rochat", "1968-05-21", "Directrice Finance", 168000, "1.00", "2008-03-01"),
            ("Marc-Antoine", "Berthoud", "1962-09-12", "Comptable senior", 102000, "1.00", "1996-08-01"),
            ("Nadia", "Benali", "1985-02-03", "Comptable", 91000, "1.00", "2015-01-15"),
            ("Julien", "Pittet", "1993-11-27", "Comptable", 86000, "0.80", "2021-04-01"),
            ("Laura", "Fontana", "1999-06-09", "Assistante comptable", 72000, "1.00", "2023-09-01"),
        )},
        {"name": "Contrôle de gestion", "members": (
            ("Sébastien", "Corboz", "1976-01-18", "Responsable contrôle de gestion", 128000, "1.00", "2012-06-01"),
            ("Anaïs", "Monnard", "1988-08-30", "Contrôleuse de gestion senior", 112000, "1.00", "2016-02-01"),
            ("Thomas", "Vuilleumier", "1991-04-12", "Contrôleur de gestion", 99000, "1.00", "2019-10-01"),
            ("Elodie", "Gachet", "1997-12-05", "Analyste financière", 85000, "0.60", "2024-01-15"),
        )},
        {"name": "Trésorerie", "members": (
            ("Patrick", "Zbinden", "1963-04-25", "Trésorier", 124000, "1.00", "2003-05-01"),
            ("Sophie", "Jaquet", "1990-09-16", "Gestionnaire de trésorerie", 94000, "0.90", "2018-07-01"),
            ("Kevin", "Mettraux", "2000-03-02", "Assistant trésorerie", 70000, "1.00", "2024-08-01"),
        )},
    )},
    {"name": "RH", "teams": (
        {"name": "Recrutement", "members": (
            ("Valérie", "Girardet", "1970-07-08", "Directrice des ressources humaines", 162000, "1.00", "2009-01-01"),
            ("Olivier", "Tinguely", "1984-10-19", "Responsable recrutement", 118000, "1.00", "2014-03-01"),
            ("Camille", "Bovet", "1992-05-06", "Chargée de recrutement", 92000, "1.00", "2020-02-01"),
            ("Léa", "Cuendet", "1998-01-22", "Assistante recrutement", 71000, "0.80", "2023-06-01"),
            ("Yannick", "Perrenoud", "1989-12-11", "Chargé de recrutement", 91000, "1.00", "2018-09-01"),
        )},
        {"name": "Paie et administration", "members": (
            ("Martine", "Aeschlimann", "1962-02-14", "Responsable paie et administration", 115000, "1.00", "1998-09-01"),
            ("Rita", "Schaller", "1971-06-30", "Gestionnaire paie senior", 92000, "0.90", "2006-04-01"),
            ("Daniel", "Mermoud", "1986-03-17", "Gestionnaire paie", 84000, "1.00", "2015-11-01"),
            ("Fatima", "El Idrissi", "1994-08-24", "Gestionnaire administration du personnel", 80000, "1.00", "2021-01-01"),
            ("Antoine", "Chevalley", "1999-10-03", "Assistant administration du personnel", 68000, "1.00", "2024-03-01"),
            ("Noémie", "Progin", "1981-07-29", "Gestionnaire paie", 83000, "0.50", "2017-05-01"),
        )},
        {"name": "Développement RH", "members": (
            ("Stéphane", "Rapin", "1975-11-02", "Responsable développement RH", 120000, "1.00", "2011-08-01"),
            ("Muriel", "Cherix", "1968-02-26", "Conseillère formation", 98000, "0.80", "2007-01-01"),
            ("Jonas", "Hostettler", "1990-06-14", "Chargé de développement RH", 94000, "1.00", "2019-04-01"),
            ("Priscilla", "Dos Santos", "1995-04-08", "Chargée de mobilité", 88000, "1.00", "2022-01-01"),
            ("Gilles", "Cottier", "1963-11-19", "Conseiller carrières", 91000, "1.00", "2000-03-01"),
        )},
        {"name": "Relations sociales", "members": (
            ("Corinne", "Blanc", "1979-09-05", "Responsable relations sociales", 126000, "1.00", "2013-10-01"),
            ("Raphaël", "Monney", "1987-01-23", "Juriste RH", 110000, "1.00", "2017-02-01"),
            ("Aline", "Savary", "1993-03-31", "Conseillère santé et sécurité", 90000, "0.70", "2021-09-01"),
            ("Emilie", "Besson", "1962-11-08", "Assistante relations sociales", 76000, "0.80", "1999-04-01"),
        )},
    )},
    {"name": "IT", "teams": (
        {"name": "Infrastructure", "members": (
            ("Philippe", "Gindroz", "1963-02-03", "Directeur des systèmes d'information", 172000, "1.00", "2010-02-01"),
            ("Mathieu", "Genoud", "1982-09-28", "Responsable infrastructure", 130000, "1.00", "2013-05-01"),
            ("Bastien", "Oberson", "1989-01-15", "Ingénieur systèmes senior", 118000, "1.00", "2016-08-01"),
            ("Inès", "Ferreira", "1994-07-21", "Ingénieure systèmes", 102000, "1.00", "2021-03-01"),
            ("Lucas", "Jolliet", "1997-11-09", "Administrateur réseaux", 95000, "1.00", "2022-10-01"),
        )},
        {"name": "Développement", "members": (
            ("Mélanie", "Pasche", "1980-05-12", "Responsable développement", 138000, "1.00", "2014-01-01"),
            ("Arnaud", "Lambelet", "1985-12-02", "Architecte logiciel", 132000, "1.00", "2015-09-01"),
            ("Zoé", "Marchand", "1991-02-18", "Développeuse senior", 119000, "1.00", "2018-04-01"),
            ("Dylan", "Ducrest", "1996-06-26", "Développeur", 100000, "1.00", "2022-02-01"),
            ("Chloé", "Nicolet", "2001-03-15", "Développeuse junior", 84000, "1.00", "2025-01-01"),
            ("Hugo", "Barraud", "1993-10-07", "Développeur", 98000, "0.80", "2021-06-01"),
        )},
        {"name": "Support utilisateurs", "members": (
            ("Béatrice", "Joye", "1978-08-14", "Responsable support utilisateurs", 108000, "1.00", "2012-09-01"),
            ("Cédric", "Paccaud", "1962-05-27", "Technicien support niveau 2", 90000, "1.00", "1999-02-01"),
            ("Samir", "Haddad", "1990-12-20", "Technicien support", 78000, "1.00", "2019-08-01"),
            ("Océane", "Rey", "1999-02-04", "Technicienne support", 74000, "0.60", "2024-09-01"),
        )},
        {"name": "Sécurité", "members": (
            ("Frédéric", "Savoy", "1974-06-30", "Responsable sécurité de l'information", 128000, "1.00", "2017-03-01"),
            ("Lisa", "Mottier", "1995-09-13", "Analyste sécurité", 112000, "1.00", "2022-05-01"),
        )},
    )},
)


def monthly_cost(annual_salary, etp):
    """Employer cost per month: smoothed gross salary x activity rate x charges coefficient."""
    value = Decimal(annual_salary) / 12 * Decimal(etp) * CHARGES
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def matricule(employee_id):
    return f"N30-{employee_id:04d}"


def department_cost(department):
    """Reference monthly cost of a department: sum of its members' employer costs."""
    return sum((monthly_cost(member[4], member[5]) for team in department["teams"]
                for member in team["members"]), Decimal("0"))
