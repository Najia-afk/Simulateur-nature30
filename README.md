# Nature 30 — simulateur de charges de personnel

[![CI](https://github.com/Najia-afk/Simulateur-nature30/actions/workflows/ci.yml/badge.svg)](https://github.com/Najia-afk/Simulateur-nature30/actions/workflows/ci.yml)
Licence [Apache-2.0](./LICENSE) · Documentation : [docs/](./docs/README.md)

Nature 30 aide une organisation à **anticiper ses charges de personnel** (groupe 30 du plan comptable suisse MCH2) :
les responsables de département construisent des scénarios d'effectifs, la Finance les approuve et publie une
projection composée sur 24 mois, les RH suivent les effectifs et importent un roster validé. Calculs en CHF au
centime, droits par rôle et par département appliqués par l'API, audit transactionnel.

> Démonstration avec une société fictive (« Helvetia Horizon », 49 personnes, 3 départements). **Toutes les
> données sont synthétiques.** Ce n'est ni un logiciel de paie, ni une comptabilité certifiée, ni un budget voté.

*English: Nature 30 is an open-source workforce and personnel-cost simulator for Swiss organisations (MCH2 group 30).
Managers draft staffing scenarios, Finance approves and publishes a composed 24-month projection, HR tracks the
roster and imports a validated Golden roster. French UI; documentation in French under [docs/](./docs/README.md).*

## Démarrage rapide

```text
git clone https://github.com/Najia-afk/Simulateur-nature30.git nature30 && cd nature30
python scripts/init_env.py                       # .env avec secrets aléatoires (mode démo pour *.localhost)
docker compose up -d --build                     # ≈ 2 minutes au premier démarrage
docker compose --profile test run --rm smoke     # vérification de bout en bout → « 0 failure(s) »
```

Ouvrir <https://nature30.localhost>, se connecter avec `admin` (mot de passe dans `.env`, `DEMO_PASSWORD_ADMIN`)
puis utiliser **« Voir en tant que »** pour découvrir les rôles Finance, RH et Responsable. Pour des scénarios
d'exemple dans tous les états : `docker compose --profile test run --rm smoke python /scripts/demo_data.py`.

Prérequis : Docker + Compose v2, 4 Go de mémoire libre, Python 3 pour le script d'initialisation. Détails,
certificat local, déploiement sur serveur et mise à jour : [docs/installation.md](./docs/installation.md).

## Fonctionnalités

| Rôle | Ce qu'il fait |
|---|---|
| Responsable de département | Voit projections, effectifs et salaires de son département ; crée, prévisualise et soumet six types de scénarios (recrutement, retraite, changement de taux, ajustement salarial, renfort temporaire, prestation externe). |
| Finance | Voit tout ; approuve ou refuse ; sélectionne des scénarios approuvés sur plusieurs pages, prévisualise la projection composée de tous les départements, détecte les conflits, publie une version atomique. |
| RH | Voit tout, salaires compris ; historique des publications ; import d'un roster Golden validé par l'API. |
| Administrateur (démo) | Aucune donnée ; bascule vers un compte de démonstration, journalisée. |

Guide complet : [docs/guide-utilisateur.md](./docs/guide-utilisateur.md). Règles de calcul : [SPECIFICATIONS.md](./SPECIFICATIONS.md).

## Aperçu

Captures de la démonstration (société fictive « Helvetia Horizon », compte Finance, données synthétiques).

![Vue d'ensemble : référence, projection publiée et écart sur 24 mois pour un département](./docs/images/vue-ensemble.png)

**Simulation interactive** sur le tableau de bord : période, courbes, scénarios à composer, point d'équilibre — calcul local
et indicatif, la publication seule fait foi.

![Panneau Simulation : période analysée, courbes, scénarios cochés et indicateurs](./docs/images/simulation.png)

![Écart du mois (barres) et écart cumulé (aire et ligne) de la simulation, avec phrase de lecture, légende et point d'équilibre](./docs/images/ecart-cumule.png)

| Scénarios (circuit brouillon → soumis → décision) | Publication (sélection, aperçu composé, confirmation) |
|---|---|
| ![Liste des scénarios avec impact CHF, période et statut](./docs/images/scenarios.png) | ![Sélection des scénarios approuvés avant publication](./docs/images/publication.png) |

| Effectifs (RH, salaires selon les droits) | Historique des publications |
|---|---|
| ![Effectifs d'un département par équipe, avec ETP, retraite et coût employeur](./docs/images/effectifs.png) | ![Historique des publications avec les scénarios inclus](./docs/images/historique.png) |

## Architecture

```text
Navigateur ──HTTPS──► Caddy ──► Keycloak 26.8 (/iam)
                        └─────► Front Flask + HTMX ──HTTP privé──► API Flask ──► PostgreSQL 19
Profils optionnels, isolés : pipeline Arrow/dbt/DuckDB (Python 3.14) → Golden NDJSON → import HTTP gouverné
```

Un seul port public ; API, PostgreSQL et Keycloak non exposés ; OIDC code + PKCE ; jetons RS256 vérifiés à chaque
requête ; secrets uniquement dans `.env`. Détails, sécurité et cadre juridique : [ARCHITECTURE.md](./ARCHITECTURE.md).

## Documentation

| Document | Contenu |
|---|---|
| [docs/installation.md](./docs/installation.md) | Prérequis, local, serveur, mise à jour, désinstallation |
| [docs/guide-utilisateur.md](./docs/guide-utilisateur.md) | Vocabulaire, parcours par rôle, messages |
| [docs/configuration.md](./docs/configuration.md) | `.env`, mode démo, Keycloak, ce qui est codé en dur |
| [docs/exploitation.md](./docs/exploitation.md) | Santé, journaux, audit, sauvegarde, migrations, incidents |
| [docs/pipeline-donnees.md](./docs/pipeline-donnees.md) | Profils ELT, contrats Silver/Golden, import |
| [docs/limites-et-feuille-de-route.md](./docs/limites-et-feuille-de-route.md) | Limites connues, chantiers suivants |
| [api/README.md](./api/README.md) · [web/README.md](./web/README.md) · [infra/README.md](./infra/README.md) | Contrat HTTP, front, Terraform Lightsail |
| [SECURITY.md](./SECURITY.md) · [CONTRIBUTING.md](./CONTRIBUTING.md) · [CHANGELOG.md](./CHANGELOG.md) | Signalement, contribution, versions |

## Contenu du dépôt

| Chemin | Rôle |
|---|---|
| `compose.yaml`, `compose.local.yaml`, `compose.demo.yaml` | Pile complète ; `local` = confiance en la CA de Caddy ; `demo` = sélecteur de comptes |
| `.env.example`, `scripts/init_env.py` | Modèle et générateur de configuration |
| `api/`, `web/` | Services Python 3.15 (Flask) |
| `data_pipeline/`, `configs/` | Pipeline Python 3.14 (Arrow, dbt, DuckDB, ADBC) et configurations versionnées |
| `deploy/` | Caddyfile, initialisation PostgreSQL, realm Keycloak |
| `scripts/` | `smoke.py` (bout en bout), `demo_data.py` (scénarios d'exemple), `import_golden.py`, `run_demo_elt.ps1` |
| `tests/` | API, front, pipeline ; fixtures synthétiques |
| `infra/` | Terraform AWS Lightsail (optionnel) |

## Tests

```text
pip install -r requirements-test.txt && python -m pytest -q tests/api tests/web tests/test_init_env.py   # Python 3.15
```

Le pipeline a sa propre suite sous Python 3.14 (`tests/data_pipeline`, voir [docs/installation.md](./docs/installation.md#6-installation-pour-le-développement)).
L'intégration continue exécute les deux suites, construit les trois images et rejoue la démonstration Silver → Golden.

## Licence

Copyright 2026 [Najia-afk](https://github.com/Najia-afk). Code sous licence [Apache 2.0](./LICENSE) (voir aussi
[NOTICE](./NOTICE)) ; htmx est inclus sous sa propre licence (`web/nature30/static/HTMX-LICENSE.txt`).
Vulnérabilités : [SECURITY.md](./SECURITY.md).
