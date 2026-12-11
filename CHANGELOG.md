# Journal des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Les dates sont celles des commits.

## [Non publié]

### Ajouté
- Documentation utilisateur et opérateur sous `docs/` (installation, guide utilisateur, configuration,
  exploitation, pipeline de données, limites et feuille de route) ; ce journal.

### Modifié
- README recentré sur l'essentiel et renvoyant vers `docs/`.
- `scripts/smoke.py` : `publish_scenarios` suit le flux de publication actuel (sélection → aperçu → confirmation),
  ce qui rétablit `scripts/demo_data.py` et `SMOKE_WORKFLOW=1`.

### Supprimé
- Dossier `sprint/` (planification interne), remplacé par la documentation ci-dessus.

## 2026-12-11

### Ajouté
- Aperçu composé en lecture seule et sélection de scénarios **entre pages** pour la publication (Finance).
- Annuaire des effectifs paginé côté serveur (recherche, filtre retraite, 25/50/100 par page), utilisable au-delà
  de 300 personnes.
- Pipeline de données isolé (Python 3.14) : preuve générique Arrow/dbt/DuckDB (`elt`) et démonstration MDM
  RH/Finance Silver → Golden via ADBC (`elt-demo`).
- Import gouverné `POST /api/v1/roster/import` (RH, atomique, idempotent, audité) et `scripts/import_golden.py`.
- Recalcul de la référence des départements après un import (`baseline.refresh`), conservation du `source_hash`
  (migration `0005`), indicateur `publication.baseline_current` et pastille « Référence modifiée depuis cette
  publication ».
- Déconnexion de bout en bout (fin de session Keycloak, `id_token_hint`).
- Audit des bascules du mode démo sous l'identité de l'administrateur (`POST /api/v1/identity/simulations`).
- Sonde de disponibilité `GET /ready` (base de données) utilisée par Compose.
- Licence Apache-2.0, `NOTICE`, `SECURITY.md`, `CONTRIBUTING.md` ; intégration continue GitHub Actions.

### Corrigé
- Un import Golden rendait toute publication impossible (référence non recalculée).
- `docker compose up` échouait sur les installations existantes (`NATURE30_SILVER_PASSWORD` exigé hors profil).
- L'import documenté répondait 404 : Caddy transmet désormais `POST /api/v1/roster/import` depuis `ADMIN_ALLOWED_IPS`.
- Import en erreur 500 sur PostgreSQL après 100 lignes (séquences non alignées sur le jeu initial ; migration `0006`).
- Dépassement horizontal à 375 px ; retraite acceptée à une date autre que le 1er du mois ; publication sur base
  vide en erreur 500 ; manifeste du pipeline avec compteurs constants ; fichiers Golden illisibles par l'hôte Linux.

### Modifié
- Documentation suisse : cohortes AVS 21, composantes 2026 des charges employeur, sous-comptes MCH2 305,
  statut LIPAD/RIPAD, portée d'eCH-0059 et du romanche.

## 2026-12-08 (`e3d64a3`)

- Page « Rôles », sélecteur de compte de démonstration, roster réaliste de 49 personnes, corrections UX et
  sécurité issues d'une revue par personas.

## 2026-12 (`bfaef3c`)

- Première version : pile Docker Compose (Caddy, Keycloak, API et front Flask, PostgreSQL) sur Alpine /
  Python 3.15, six types de scénarios, workflow brouillon → soumis → décision → publication, Terraform Lightsail.
