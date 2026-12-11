# Nature 30 — simulateur de charges de personnel

Démo de pilotage budgétaire inspirée du plan comptable suisse MCH2 (groupe 30, charges de personnel) :
une société fictive (Helvetia Horizon, CHF), trois départements, 24 mois de projections. Les responsables
construisent des scénarios, la Finance les approuve et publie. Toutes les données sont synthétiques.

Pile : Caddy (HTTPS automatique) → front Flask/HTMX → API Flask → PostgreSQL 19, identité Keycloak 26.8.
Front et API tournent sur Alpine / Python 3.15 (dépendances épinglées). Keycloak est l'image officielle
(Red Hat UBI : il n'existe pas d'image Alpine officielle). Tout est lancé par `docker compose`.

## Démarrage local (Docker)

```text
python scripts/init_env.py          # crée .env avec des secrets aléatoires (py sous Windows)
docker compose up -d --build        # ~2 min au premier démarrage (Keycloak)
docker compose --profile test run --rm smoke    # vérification de bout en bout
```

Ouvrir <https://nature30.localhost>. Caddy signe avec sa propre autorité locale : le navigateur affichera
un avertissement tant qu'elle n'est pas approuvée. Pour l'approuver (Windows) :

```text
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt nature30-local-ca.crt
certutil -addstore -user Root nature30-local-ca.crt
```

Comptes de démo (mots de passe dans `.env`, générés par `init_env.py`) :

`init_env.py` ne révèle jamais les valeurs générées dans sa sortie : elles restent dans `.env`, à ne pas partager.
Les comptes intégrés sont désactivés à l'import et ne sont activés qu'en mode démo (`DEMO_MODE=true`).

| Compte | Rôle | Voit / fait |
|---|---|---|
| `admin` | Administrateur de la démo | Aucune donnée métier ; **« Voir en tant que »** bascule vers un autre compte sans reconnexion |
| `finance` (Sébastien Corboz) | Finance | Tout lire, approuver/refuser, publier |
| `hr` (Stéphane Rapin) | RH | Tout lire, salaires compris, historique des publications |
| `manager-finance` (Isabelle Rochat), `manager-rh` (Valérie Girardet), `manager-it` (Philippe Gindroz) | Responsable de département | Son département et ses salaires ; crée et soumet ses scénarios |

Jeu de données : 49 personnes (Finance 12, RH 20, IT 17) avec matricule, fonction, âge, ETP et salaire.
Pour une démo vivante (scénarios en brouillon, soumis, approuvés, refusés et publiés) :

```text
docker compose --profile test run --rm smoke python /scripts/demo_data.py
```

`SMOKE_WORKFLOW=1` (`docker compose --profile test run --rm -e SMOKE_WORKFLOW=1 smoke`) joue aussi création →
soumission → approbation → publication : à réserver à une pile jetable.

## Déploiement sur une VM AWS (Lightsail)

1. `infra/` (Terraform) crée l'instance Ubuntu 24.04 de 2 Go, l'IP statique et les ports 22 (vos IP), 80, 443.
   Au premier boot, `infra/bootstrap.sh` installe Docker, Compose et 2 Go de swap. Aucun secret n'y figure.

   ```text
   cd infra && terraform init && terraform apply -var 'ssh_allowed_cidrs=["<votre-ip>/32"]' -var key_pair_name=<cle-lightsail>
   ```

   Sans Terraform : créer l'instance à la main (Ubuntu 24.04, 2 Go), ouvrir 80/443 et exécuter `bootstrap.sh`.
2. Un nom DNS est obligatoire pour le certificat Let's Encrypt : enregistrement A vers l'IP, ou le nom gratuit
   `<ip-avec-tirets>.sslip.io` (affiché par `terraform output sslip_host`).
3. Sur la VM :

   ```text
   git clone <votre-depot> nature30 && cd nature30
   python3 scripts/init_env.py --host <nom-dns> --demo
   docker compose up -d --build
   docker compose --profile test run --rm smoke
   ```

   `--demo` active le sélecteur « Voir en tant que » de l'administrateur ; **sans `--demo`, il est désactivé**
   (défaut pour un hôte public : le compte `admin` et le client Keycloak associé sont alors coupés). `init_env.py
   --host` produit un `.env` de production (pas de CA locale). Le certificat est obtenu au premier accès
   (quelques secondes). Conserver `.env` hors Git : il contient tous les secrets. Pour changer de mode plus tard :
   `DEMO_MODE=true|false` dans `.env` **et** présence de `compose.demo.yaml` dans `COMPOSE_FILE`, puis
   `docker compose up -d`.

Mesure locale (Docker Desktop) : Keycloak ≈ 775 Mo, API ≈ 141 Mo, front ≈ 87 Mo, PostgreSQL ≈ 100 Mo,
Caddy ≈ 26 Mo, soit ≈ 1,1 Go au repos ; des plafonds par conteneur sont définis dans `compose.yaml`. Le
démarrage de Keycloak est le pic : garder le swap.

## Exploitation

| Besoin | Commande |
|---|---|
| État / journaux | `docker compose ps` · `docker compose logs -f web api keycloak` |
| Mise à jour | `git pull && docker compose up -d --build` (les migrations sont rejouées par le service `init`). Depuis la version qui a ajouté la démo MDM, `NATURE30_SILVER_PASSWORD` est facultatif dans `.env` : il n'est lu que par le profil `elt-demo` |
| Sauvegarde | `docker compose exec -T postgres pg_dumpall -U postgres > sauvegarde.sql` (à chiffrer et stocker hors VM) |
| Remise à zéro | `docker compose down -v` (supprime données, sessions et certificats) |
| Console Keycloak | `https://<hôte>/iam/admin`, compte `KEYCLOAK_ADMIN_USER` ; limitée par `ADMIN_ALLOWED_IPS` (défaut : réseaux privés). Depuis Internet, `curl -I https://<hôte>/iam/admin/` doit répondre **403** : à vérifier après déploiement, puis renseigner votre IP (`ADMIN_ALLOWED_IPS=203.0.113.7`) pour l'utiliser |

Les mots de passe PostgreSQL, le realm et les comptes de démo ne sont appliqués qu'à la **première**
initialisation des volumes ; modifier `.env` ensuite ne les change pas (`down -v` pour repartir de zéro, ou
changer les mots de passe dans PostgreSQL/Keycloak).

## Tests

```text
pip install -r requirements-test.txt
python -m pytest -q tests/api tests/web   # API et front, SQLite + jetons RSA synthétiques
```

Exécutés sur `python:3.15-alpine` (même base que les images). Le test de bout en bout réel est le service
`smoke` ci-dessus (Keycloak, PostgreSQL et Caddy réels).

## Isolated Arrow/dbt ingress proof of concept

The optional `elt` profile is a separate Python 3.14 runtime; it is not installed in the Python 3.15 web/API
images. dbt's [compatibility matrix](https://docs.getdbt.com/faqs/Core/install-python-compatibility) lists
Python 3.14 for dbt v1.12; the application remains on Python 3.15. It demonstrates a synthetic 300-person
Parquet → Arrow → Parquet → dbt roster flow. Its canonical
Parquet columns are `person_id` (string), `department` (string), `job_title` (string), `fte` (float64), and
`is_manager` (boolean). `configs/demo.yml` is versioned, rejects unknown keys/rules, and can select only
checked-in dbt models. The source adapter supports read-only Parquet and read-only PostgreSQL extraction;
credentials, if ever approved for a later source-specific ticket, are named via an environment variable and
are never stored in YAML. This ticket does not configure or connect any real source and does not import into
the application database. Parquet is read in Arrow batches; PostgreSQL uses a read-only server-side cursor
with 1,000-row batches. Landing is written incrementally, and DuckDB exports with `COPY` rather than
materializing the full result in Python. This keeps transfer memory bounded, but the 300-row proof is not a
large-scale performance certification.

Run only the one-shot command below; it does not start the regular stack or need a second stack. The Compose
service has no network, has no dependency on app services, serializes jobs using a shared atomic lock, allows
one CPU/thread, caps DuckDB at 512 MiB and the container at 768 MiB, and bounds temporary storage to 144 MiB
(16 MiB `/tmp` + 128 MiB `/work` tmpfs). A small lock file in the ignored `.test-data/elt-lock` host folder
serializes concurrent invocations; if a hard kill leaves the lock behind, remove it only after confirming
there is no pipeline job running. The output is temporary and disappears with `--rm`.

```powershell
docker compose --profile elt run --build --rm --no-deps pipeline validate --config /configs/demo.yml
docker compose --profile elt run --rm --no-deps pipeline run --config /configs/demo.yml --input /tests/fixtures/people_300.parquet --work-dir /work --lock-dir /lock
```

Non-Docker validation and synthetic tests:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r data_pipeline/requirements.txt pytest==9.2.0
.\.venv\Scripts\python.exe -m pytest -q tests/data_pipeline
.\.venv\Scripts\python.exe -m data_pipeline.cli validate --config configs/demo.yml
.\.venv\Scripts\python.exe -m data_pipeline.cli run --config configs/demo.yml --input tests/fixtures/people_300.parquet
```

Keep these packages in the isolated Python 3.14 virtual environment, not alongside the Python 3.15 web/API
test dependencies in `requirements-test.txt`.

This generic slice is not production ingestion. Real-source discovery, owner approval, credential setup, and
deployment integration remain blocked pending source-owner and governance approval.

## Synthetic HR/Finance MDM demo (N30-S05–S07)

The separate `elt-demo` profile demonstrates a 300-person, explicitly fictitious workforce flow. HR is the
employee master for names, organization, role, dates, and activity; Finance supplies compensation. Versioned
`configs/demo_sources.json` maps their intentionally different CSV schemas and stable `SYN-####` keys. The
checked-in dbt models load the inputs to a dedicated Silver PostgreSQL schema through ADBC, read them back as
Arrow batches, reconcile the source keys and organization fields, and apply configurable CHF salary, activity,
and employment-age rules in DuckDB before writing a Golden NDJSON roster and a manifest with row counts,
source hash, model list, and DQ results.

Run the bounded Windows Docker demo from the repository root:

```powershell
.\scripts\run_demo_elt.ps1
```

On a Linux host, create the output directory first so that the non-root pipeline (UID 10001) can write to it
(Docker would otherwise create the bind mount as root): `mkdir -p .test-data/demo && chmod 0777 .test-data/demo`
(same for `.test-data/elt-lock` with the `elt` profile), then run the two Compose commands of the script with
`NATURE30_SILVER_PASSWORD` set in the environment.

It generates a one-run-only Silver password in the process environment, starts only the isolated `silver-demo`
dependency and `pipeline-demo` one-shot service, then stops Silver. Silver is on an internal network unavailable
to the Nature 30 app and uses a memory-backed temporary filesystem; it is not persisted. The pipeline has 0.75
CPU, 768 MiB RAM/swap, one DuckDB thread and a 512 MiB DuckDB limit. Golden output remains as synthetic files
under `.test-data/demo/<run-id>/` for explicit review and import. No real datasource or app database is contacted
by the pipeline.

To push reviewed Golden data into the application, use an existing short-lived Bearer token for the `hr` role.
The importer reads the manifest and NDJSON, then makes one authenticated request to
`POST /api/v1/roster/import`; it never opens a database connection. The API is otherwise not published: Caddy
forwards **only** this route, **only** from `ADMIN_ALLOWED_IPS` (same policy as the Keycloak console), and the API
still verifies the HR token. In demo mode the token can be obtained with the password grant of the `nature30-demo`
client; for a real deployment, provision a dedicated confidential Keycloak client with the `hr` role instead.
Supply the token only through the process environment (never a command argument or config file):

```powershell
$env:NATURE30_API_URL = "https://nature30.example.org"
$env:NATURE30_BEARER_TOKEN = "<short-lived HR access token>"
py -3.14 scripts/import_golden.py --output-dir .test-data/demo/<run-id>
Remove-Item Env:NATURE30_BEARER_TOKEN, Env:NATURE30_API_URL
```

The API accepts only synthetic `SYN-`/`DEMO-` matricules, known department/team pairs, validated dates and bounded
CHF salaries/ETP values. Imports are atomic, idempotent by run ID and content hash, capped at 10,000 rows and
8 MiB, and recorded with actor/run/hash/count audit metadata—not the submitted roster. Only HR receives
`roster:import`; the demo `admin` role still has no business-data access. Importing the fixture adds 300 named
fictional staff to the 49-person application seed (349 total); it does not create or alter login identities.
In the same transaction the API recomputes the reference projection (`baseline`) of every department whose cost
changed and audits it (`baseline.refresh`). Consequences to explain to users: unpublished scenarios of those
departments become stale and must be recreated, published figures stay as they were and the dashboard flags them
as older than the roster change until Finance publishes again.

The generic connector config also supports the existing Parquet and read-only PostgreSQL adapters plus an ADBC
PostgreSQL adapter. ODBC vendor drivers are deliberately not bundled: trusted installed plugins may register
entry points in `nature30.data_pipeline.connectors` implementing `ODBCSourcePlugin.read_batches(dsn, schema,
table, columns) -> Iterator[pyarrow.RecordBatch]`. JSON references installed plugin names, validated identifiers,
and environment variable names only; it cannot provide arbitrary SQL or driver code.

CI runs the API/web tests, Python 3.14 pipeline tests, Docker image builds, and the synthetic Silver-to-Golden
Compose integration. There is no deployment/CD target in this repository; a real source, data-governance review,
and approved deployment environment are still required before shipping production ingestion.

## Contenu du dépôt

| Chemin | Rôle |
|---|---|
| `compose.yaml`, `compose.local.yaml`, `compose.demo.yaml` | Pile complète ; `local` ajoute la confiance en la CA de Caddy, `demo` ce qu'il faut au sélecteur « Voir en tant que » |
| `.env.example` | Modèle de configuration ; `scripts/init_env.py` génère `.env` |
| `deploy/` | Caddyfile, script d'initialisation PostgreSQL, realm Keycloak (comptes de démo) |
| `api/`, `web/` | Services Python (README de chacun pour le contrat et la configuration) |
| `data_pipeline/`, `configs/`, `tests/data_pipeline/` | Pipeline Arrow/Parquet/dbt isolé et opt-in ; aucune dépendance des services applicatifs |
| `infra/` | Terraform Lightsail + bootstrap Docker |
| `scripts/` | `init_env.py`, `smoke.py` (test de bout en bout), `demo_data.py` (scénarios d'exemple) |
| `SPECIFICATIONS.md`, `ARCHITECTURE.md` | Règles métier, sécurité, cadre juridique |

## Sécurité et limites

- Un seul port public (80/443, Caddy) ; API, PostgreSQL et Keycloak ne sont pas publiés ; réseau de données interne ;
  console Keycloak et endpoint `/token` fermés aux IP publiques.
- Secrets uniquement dans `.env` (ignoré par Git, mode 0600) ; aucun mot de passe par défaut connu.
- Nœud unique : pas de haute disponibilité ; sauvegardes à votre charge ; certificats gérés par Caddy.
- La déconnexion ferme aussi la session SSO Keycloak du navigateur ; un droit retiré agit à l'expiration du jeton (15 min).
- Le mode démo (administrateur qui simule des comptes) n'est pas fait pour de vraies données ; il est désactivé
  par défaut sur un hôte public.
- Ce n'est ni de la paie, ni un budget voté, ni une conformité juridique : voir `ARCHITECTURE.md`.

## Licence

Code distribué sous licence [Apache 2.0](./LICENSE). Les données, personnes et comptes sont fictifs. Signalement
de vulnérabilités : voir [SECURITY.md](./SECURITY.md) ; contributions : [CONTRIBUTING.md](./CONTRIBUTING.md).
htmx est inclus sous sa propre licence (`web/nature30/static/HTMX-LICENSE.txt`).
