# Pipeline de données et import

Deux chemins coexistent, tous deux **opt-in**, **one-shot**, exécutés dans des conteneurs Python 3.14 isolés
(image distincte des services applicatifs en Python 3.15), **sans accès à la base de l'application** :

| Profil Compose | Rôle | Entrée | Sortie | Importable dans l'application ? |
|---|---|---|---|---|
| `elt` | Preuve générique « source → Arrow/Parquet → dbt/DuckDB → contrôles qualité » | Parquet, PostgreSQL (lecture seule), ADBC PostgreSQL, plugin ODBC | Parquet canonique temporaire + artefacts dbt dans un tmpfs | **Non** (schéma à 5 champs sans salaire ni dates) |
| `elt-demo` | Démonstration MDM RH/Finance : Silver PostgreSQL → réconciliation → Golden | deux CSV synthétiques de 300 lignes | `golden_roster.ndjson` + `manifest.json` dans `.test-data/demo/<run-id>/` | **Oui**, via `scripts/import_golden.py` |

Aucune source réelle n'est configurée ni autorisée ; les identifiants n'existent que sous forme de **noms de
variables d'environnement**, jamais dans les fichiers de configuration.

## 1. Démonstration MDM Silver → Golden (`elt-demo`)

### Flux

```text
hr_directory.csv ─┐                     ┌─ stg_demo_hr ──────┐
                  ├─ Arrow → Parquet ─ ADBC ─► Silver PostgreSQL ─ Arrow ─► DuckDB/dbt ─┤                    ├─ demo_golden_roster ─► NDJSON + manifeste
finance_payroll.csv┘   (éphémère, réseau interne dédié)      └─ stg_demo_finance ─┘   demo_roster_quality (bloquant)
```

- **Clés et propriétaires** : jointure sur le matricule synthétique `SYN-####`. Les RH sont maîtres de l'identité
  et de l'organisation (nom, dates, département, équipe, fonction, ETP) ; la Finance de la rémunération
  (salaire annuel brut CHF à 100 %, 13e inclus).
- **Contrôles bloquants** (`demo_roster_quality.sql`) : doublons de clé dans chaque source, clé RH sans paie,
  paie sans fiche RH, divergence département/équipe/fonction entre sources, champs RH invalides (dates, ETP hors
  bornes, embauche avant l'âge minimum), paie invalide (salaire hors bornes, devise ≠ CHF). Une seule anomalie
  empêche l'export Golden ; le manifeste contient le nombre mesuré d'anomalies par règle (0 partout en cas de succès).
- **Configuration versionnée** `configs/demo_sources.json` : correspondance des colonnes, politique de
  survivance, seuils de qualité (`fte_min/max`, `salary_min/max_chf`, `minimum_age_at_hire`). Le validateur
  refuse toute clé inconnue, tout chemin hors des fixtures livrées et toute source non synthétique.
- **Ressources** : 0,75 CPU, 768 Mo, un thread DuckDB, 512 Mo DuckDB, `read_only`, tmpfs 16 + 128 Mo, utilisateur
  non root (UID 10001). Silver est une base PostgreSQL en mémoire temporaire, détruite avec le conteneur.

### Exécuter

Windows (génère un mot de passe Silver à usage unique, démarre Silver, lance le pipeline, arrête Silver) :

```powershell
.\scripts\run_demo_elt.ps1
```

Linux/macOS :

```text
mkdir -p .test-data/demo && chmod 0777 .test-data/demo        # le pipeline écrit en UID 10001
export NATURE30_SILVER_PASSWORD=$(openssl rand -base64 24)
docker compose --profile elt-demo run --build --rm pipeline-demo
docker compose --profile elt-demo stop silver-demo
```

Sortie : `.test-data/demo/<run-id>/manifest.json` (version de schéma, `run_id`, `source_hash` des sources et de la
configuration, nombre de lignes, modèles exécutés, anomalies par règle) et `golden_roster.ndjson` (une ligne JSON
par personne : `matricule, first_name, last_name, department, team, birth_date, hire_date, job_title, is_manager,
etp, annual_salary`).

## 2. Import gouverné dans l'application

L'import est une **requête HTTP distincte** vers l'API, jamais un accès direct à la base.

```text
POST https://<hôte>/api/v1/roster/import      Authorization: Bearer <jeton RH>
```

- **Qui** : uniquement un compte portant le rôle `hr` (`roster:import`).
- **D'où** : Caddy ne transmet cette route qu'aux IP de `ADMIN_ALLOWED_IPS` ; toute autre route `/api` répond 404.
- **Quoi** : 1 à 10 000 lignes, 8 Mio maximum, matricules `SYN-`/`DEMO-` uniquement, départements et équipes
  **déjà existants**, dates ISO valides, ETP 0,01–1,00, salaire 0–500 000 CHF.
- **Comment** : atomique (tout ou rien) ; idempotent par `run_id` + empreinte du contenu (rejeu → `200`, même
  `run_id` avec contenu différent → `409`) ; mise à jour si le matricule existe, création sinon ; **aucune
  suppression**.
- **Effets** : recalcul de la **référence** des départements dont le coût a changé (événement d'audit
  `baseline.refresh`), conservation de `run_id`, `content_hash`, `source_hash`, acteur et horodatage
  (`golden_import_runs`), événement d'audit `roster.import`. Les scénarios non publiés des départements
  touchés deviennent périmés ; la dernière publication est signalée comme antérieure au changement.

### Lancer l'import

```powershell
$env:NATURE30_API_URL = "https://nature30.example.org"
$env:NATURE30_BEARER_TOKEN = "<jeton d'accès RH de courte durée>"
py -3.14 scripts/import_golden.py --output-dir .test-data/demo/<run-id>        # --ca-bundle <fichier> en local
Remove-Item Env:NATURE30_BEARER_TOKEN, Env:NATURE30_API_URL
```

Le script vérifie le manifeste (schéma, `run_id`, empreinte, zéro anomalie, cohérence des comptes) et les lignes
avant d'envoyer une seule requête, puis contrôle que la réponse correspond au manifeste.

**Obtenir un jeton RH** : en mode démo, un *password grant* sur le client `nature30-demo` avec le compte `hr`
(depuis un réseau autorisé) ; pour un déploiement réel, créer dans Keycloak un client confidentiel dédié avec un
compte de service portant le rôle `hr`, et conserver son secret hors du dépôt.

### Vérifier

- Page **Effectifs** (RH) : les personnes `SYN-####` apparaissent dans leurs équipes ; les totaux du département
  incluent leur coût.
- Page **Vue d'ensemble** : la référence correspond aux nouveaux effectifs ; si une publication existait, la
  pastille « Référence modifiée depuis cette publication » invite la Finance à publier à nouveau.
- Audit : `SELECT action, target FROM audit_events WHERE action IN ('roster.import', 'baseline.refresh');`

## 3. Preuve générique (`elt`)

```powershell
docker compose --profile elt run --build --rm --no-deps pipeline validate --config /configs/demo.yml
docker compose --profile elt run --rm --no-deps pipeline run --config /configs/demo.yml --input /tests/fixtures/people_300.parquet --work-dir /work --lock-dir /lock
```

`configs/demo.yml` (YAML strict, clés inconnues refusées) décrit la source (`parquet`, `postgres`, `adbc_postgres`,
`odbc` + nom de plugin), la correspondance vers le schéma canonique `person_id, department, job_title, fte,
is_manager`, les règles (`not_null`, `unique`, `range`) et les modèles dbt autorisés. Les requêtes sont construites
à partir d'identifiants validés ; aucune requête SQL n'est lue depuis la configuration. Le conteneur n'a **aucun
réseau**. Un verrou dans `.test-data/elt-lock` sérialise les exécutions (sur Linux, créer ce dossier en écriture
pour l'UID 10001).

Les connecteurs ODBC ne sont **pas** fournis : un paquet installé et approuvé peut enregistrer un *entry point*
`nature30.data_pipeline.connectors` implémentant `read_batches(dsn, schema, table, columns) -> Iterator[pyarrow.RecordBatch]`.

## 4. Fidélité des données et limites

| Sujet | État |
|---|---|
| Montants et taux | `DECIMAL(12,2)` / `DECIMAL(4,2)` dans DuckDB, chaînes à deux décimales dans le NDJSON, `Decimal` et `NUMERIC` côté API : pas de flottant sur le chemin démo. Le chemin générique utilise `float64` pour `fte`. |
| Dates | ISO 8601 de bout en bout ; stockées en texte `YYYY-MM-DD` dans l'application. |
| Provenance | `source_hash` (configuration + fichiers sources) calculé par le pipeline et conservé par l'API. |
| Évolution de schéma | Contrats figés (`version: 1`, `schema_version: 1`) ; toute évolution demande une nouvelle version. |
| Fraîcheur, relances, planification | Aucune : exécution manuelle, pas de métadonnées de fraîcheur. |
| Concurrence | Le profil générique est verrouillé ; le profil démo recrée Silver à chaque exécution. |
| Annulation | Pas de retour arrière d'un import : réimporter un jeu corrigé ou restaurer une sauvegarde. |
| Source réelle | Non prise en charge : la configuration démo n'accepte que les fixtures livrées, et le chemin générique ne produit pas le schéma d'import. Voir la [feuille de route](./limites-et-feuille-de-route.md). |
