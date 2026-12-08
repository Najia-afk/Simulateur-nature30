"""Populate the running stack with realistic sample scenarios (draft, submitted, approved, rejected, published).

    docker compose --profile test run --rm smoke python /scripts/demo_data.py

Uses the real application flows and the demo accounts. Run it once on a fresh stack.
"""
import sys

import smoke

START = smoke.START
LAST = f"{int(START[:4]) + 1}-12-31"


def main():
    sessions = {}
    for name in ("manager-finance", "manager-rh", "manager-it", "finance"):
        s, r = smoke.session_for(name)
        if r is None or r.status_code != 200:
            sys.exit(f"cannot log in as {name}")
        sessions[name] = s
    finance = sessions["finance"]

    def draft(account, department, **fields):
        sid, r = smoke.create_scenario(sessions[account], department, **fields)
        if sid is None:
            sys.exit(f"scenario '{fields['name']}' refused (HTTP {r.status_code})")
        return sid

    retirement = draft("manager-rh", 2, kind="retirement", target="employee:206",
                       name="Départ à la retraite de Martine Aeschlimann",
                       reason="65 ans atteints en février 2027 ; remplacement traité séparément.",
                       start_date="2027-03-01", end_date=LAST)
    temp = draft("manager-finance", 1, kind="temporary_staff", target="team:11",
                 name="Renfort comptable pour la clôture annuelle",
                 reason="Pic d'activité de clôture, contrat de trois mois.",
                 start_date="2027-01-15", end_date="2027-03-31", monthly_salary="7200.00", etp="1.00")
    rate = draft("manager-finance", 1, kind="activity_change", target="employee:111",
                 name="Passage à 80 % de Sophie Jaquet",
                 reason="Demande de réduction du taux d'activité.",
                 start_date="2027-09-01", end_date=LAST, etp="0.80")
    hire = draft("manager-it", 3, kind="recruitment", target="team:32",
                 name="Recrutement d'un développeur senior",
                 reason="Renforcer l'équipe Développement avant la refonte du portail.",
                 start_date="2027-04-01", end_date=LAST, monthly_salary="10300.00", etp="1.00")
    audit = draft("manager-it", 3, kind="external_service", target="team:34",
                  name="Audit de sécurité externe",
                  reason="Test d'intrusion annuel par un prestataire.",
                  start_date="2027-05-01", end_date="2027-06-30", monthly_cost="8500.00")
    draft("manager-rh", 2, kind="salary_adjustment", target="team:22",
          name="Ajustement salarial de 2 % pour l'équipe Paie",
          reason="Rattrapage par rapport au marché, à valider.",
          start_date="2027-07-01", end_date=LAST, percent="2.00")

    for account, sid in (("manager-rh", retirement), ("manager-finance", temp),
                         ("manager-finance", rate), ("manager-it", hire), ("manager-it", audit)):
        smoke.submit_scenario(sessions[account], sid)
    for sid in (retirement, temp, rate):
        smoke.decide_scenario(finance, sid, "approve", "Conforme aux hypothèses budgétaires.")
    smoke.decide_scenario(finance, audit, "reject", "Budget non prévu cette année.")
    r = smoke.publish_scenarios(finance, [retirement, temp, rate])
    print("sample scenarios created; publication HTTP", r.status_code)
    sys.exit(0 if r.status_code == 200 else 1)


if __name__ == "__main__":
    main()
