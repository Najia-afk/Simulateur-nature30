# API Nature 30

Flask + SQLAlchemy + Alembic, servie par Gunicorn sur Alpine / Python 3.15. L'API est privée : seul le
front l'appelle (réseau Docker), avec le jeton Bearer de l'utilisateur. Elle est seule responsable des
autorisations.

## Configuration

| Variable | Rôle |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://…` (SQLite accepté pour les tests). Seule source de configuration de la base. |
| `OIDC_ISSUER` | URL exacte du realm, HTTPS sans slash final. Les clés sont lues à `<issuer>/protocol/openid-connect/certs`. |
| `OIDC_AUDIENCE` | Audience exigée dans le jeton (`nature30-api`). |

Le jeton doit être RS256 avec `iss`, `aud`, `exp`, `sub` et `realm_access.roles` ; un manager porte aussi
`department_id` (entier positif ou chaîne décimale). Aucun mode de contournement n'existe : si la clé ne
peut pas être récupérée ou le jeton vérifié, l'accès est refusé.

## Commandes

```text
python -m alembic -c api/alembic.ini upgrade head
python -m flask --app api.wsgi init-demo --start 2027-01 --if-empty
```

`init-demo` crée la société fictive (3 départements, 11 équipes, 49 personnes avec matricule, fonction, âge et
salaire — `api/roster.py` —, 24 mois). Sans
`--if-empty`, il refuse une base déjà peuplée ; avec, il ne fait rien. Le service `init` de `compose.yaml`
exécute ces deux commandes à chaque démarrage (idempotent). Après une mise à jour d'image,
`docker compose up -d --build` rejoue les migrations avant le démarrage de l'API.

Tests (depuis la racine) : `pip install -r requirements-test.txt && python -m pytest -q tests/api`.

## Contrat HTTP v1

Toutes les routes sauf `/health` exigent un Bearer. Cette route renvoie `{"status":"ok"}`
et ne vérifient que le processus. Réponses JSON, dates `YYYY-MM-DD`, mois `YYYY-MM`, montants CHF en chaînes
décimales. `Cache-Control: no-store` et `X-Request-ID` sont renvoyés.

| Route | Résultat et autorisation |
|---|---|
| `GET /api/v1/departments` | `{departments:[{id,name}]}`. RH/Finance : tous ; manager : le sien. |
| `GET /api/v1/projections?department_id=1` | `{department,months:[{month,baseline,scenario,delta,...}],publication,charges_coefficient}`. Dernière publication ; avant la première : base seule et `publication:null`. |
| `GET /api/v1/projections?department_id=1&run_id=1` | Publication historique du département autorisé. |
| `GET /api/v1/projections?department_id=1&scenario_id=1` | Aperçu d'un scénario sur la base courante (ne publie rien). Champs en plus : `baseline_etp`, `baseline_nature30`, `baseline_external`, `delta_nature30`, `delta_external`. |
| `GET /api/v1/me` | Identité du jeton : nom, rôles reconnus, département, permissions effectives avec périmètre (`all` ou `department`). Tout compte authentifié. |
| `GET /api/v1/roles` | Catalogue en lecture seule : permissions, rôles et leurs droits, règles incontournables. Tout compte authentifié. |
| `GET /api/v1/employees?department_id=1` | Effectifs par équipe : matricule, nom, fonction, âge, ETP, date de retraite (65 ans) ; salaire annuel et coût mensuel seulement avec `salary:read` (RH, Finance, responsable de son département). |
| `GET /api/v1/targets?department_id=1` | `{teams,employees,horizon}` ; chaque personne : `id,name,team_id,matricule,job_title,etp,age,retirement_date`, jamais de salaire. |
| `GET /api/v1/scenarios` | `{scenarios,next_offset}` ; chaque scénario porte aussi `department_name`, `target_label`, `author_name`, `decided_by_name` (noms issus des claims du jeton, bornés à 120 caractères) ; filtre `department_id`, `limit` 1–100 (défaut 100), `offset`. |
| `GET /api/v1/scenarios/<id>` | Détail dans le périmètre autorisé ; 404 sinon. |
| `POST /api/v1/scenarios` | Manager de son département ; `201` et `{scenario}`. |
| `POST /api/v1/scenarios/<id>/submit` | Manager auteur du brouillon. |
| `POST /api/v1/scenarios/<id>/decision` | Finance autre que l'auteur, scénario soumis. Corps `{"decision":"approve"\|"reject","reason":"…"}` ; motif obligatoire pour un refus. |
| `POST /api/v1/reconciliations` | Finance ; corps `{"scenario_ids":[…]}` (0 à 100 identifiants distincts, tous approuvés). `201` nouvelle publication, `200` rejeu identique. |
| `GET /api/v1/reconciliations` | RH/Finance ; historique paginé, du plus récent au plus ancien. |
| `GET /api/v1/reconciliations/<id>` | RH/Finance ; métadonnées et décisions de la publication. |

`scenario_id` et `run_id` sont incompatibles. L'aperçu et l'approbation sont refusés en 409 si l'empreinte
des sources manque ou a changé ; un refus motivé reste possible. Une publication remplace le jeu publié pour
tous les départements ; une sélection vide publie la base seule. `delta = scenario - baseline`.

RH/Finance lisent tous les départements ; un manager lit le sien ; les autres rôles ne lisent rien. Une
identité Finance ne peut pas décider de son propre scénario. Scénario hors périmètre : 404 ; département
explicite hors périmètre : 403. Erreurs `{error:"…"}` : 400 entrée invalide, 401 jeton absent ou invalide,
403 interdit, 404 introuvable, 409 transition impossible, 413 corps trop grand. Une erreur interne renvoie un
500 générique et journalise uniquement la catégorie et l'identifiant de corrélation.

La publication refuse en 409 les scénarios manquants, non approuvés, périmés ou sans empreinte, ainsi que
tout chevauchement sur le même mois et la même personne entre retraite, changement d'ETP et ajustement
salarial (`conflicts` avec le code `overlapping_person_month`). Une base incomplète ou un cumul négatif la
bloque aussi.

Exemple de création (toutes les clés sont requises) :

```json
{
  "department_id": 1,
  "name": "Renfort fictif",
  "reason": "Besoin temporaire",
  "kind": "recruitment",
  "target_type": "team",
  "target_id": 11,
  "start_date": "2027-01-16",
  "end_date": "2027-12-31",
  "parameters": {"monthly_salary": "8000.00", "etp": "1.00"}
}
```

| `kind` | `target_type` | `parameters` |
|---|---|---|
| `recruitment`, `temporary_staff` | `team` | `monthly_salary`, `etp` |
| `retirement` | `employee` | `{}` ; `end_date` = dernier jour de l'horizon |
| `activity_change` | `employee` | `etp` final |
| `salary_adjustment` | `employee` ou `team` | `percent`, de -100 à 1000 |
| `external_service` | `team` | `monthly_cost` |

Paramètres numériques : chaînes décimales à deux décimales au plus ; ETP de 0,01 à 1. Recrutement et renfort :
`salaire mensuel brut lissé à 100 % (13e inclus) × ETP × 1,20` ; le coût d'une personne existante est
`salaire annuel ÷ 12 × ETP × 1,20` ; prestation externe sans charges ; un mois partiel est proratisé au nombre de
jours calendaires puis arrondi au centime `ROUND_HALF_UP`. Calculs de démonstration, pas de la paie.

## Traçabilité

Création, soumission, décision et publication écrivent un événement d'audit (acteur `sub`, cible, horodatage
UTC, identifiant de corrélation, sans montant ni jeton) dans la même transaction que l'action : l'échec de
l'audit annule l'action. La publication est sérialisée par verrou de ligne et atomique ; un échec conserve la
publication précédente. L'empreinte SHA-256 de l'entrée est une empreinte, pas un instantané restaurable des
sources.

## Limites connues

Pas de modification ni de reprise d'un brouillon ou d'un refus ; pas d'ETP projeté ; paramètres, taux de charges
(1,20) et imputations non configurables ; lectures et refus non audités ; la révocation d'un droit n'agit qu'à
l'expiration du jeton (15 minutes). Migration `0003` : sur une base déjà peuplée avant cette version, les personnes
reçoivent des valeurs neutres (nom entier dans `first_name`, matricule `N30-<id>`) ; pour retrouver le jeu complet,
repartir d'un volume vierge (`docker compose down -v`).
