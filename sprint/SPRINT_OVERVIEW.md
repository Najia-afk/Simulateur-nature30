# Nature 30 — Sprint plans

- **Theme:** Stackable projections, a roster that scales past the demo, and a modular data-ingress boundary
- **Planning baseline:** 10 working days after owner approval
- **Estimate:** 23 points, provisional until the team confirms capacity
- **Status:** Sprint 01 and Sprint 02 synthetic scope complete locally. Hosted CI and production deployment remain pending.
- **Branch:** `feature/nature30-scenario-stack-data`

## Product goal

Evolve Nature 30 from a synthetic-data demo into an open-source, configurable simulator that can be adapted by
Swiss public-sector organizations. A user must be able to compose and remove scenarios before publishing;
the interface must remain usable for at least 300 people; and data-engineering work must have a clear,
config-driven path from an external source through Arrow/Parquet and dbt SQL into the simulator.

This sprint is a foundation, not a claim of production readiness, Swiss-wide legal compliance, or support for
every cantonal source. No real HR data or live external source is available in this repository. Use synthetic
fixtures until the owner identifies a source and authorizes a connection.

## Repository baseline at sprint start

| Finding | Evidence and consequence at sprint start |
|---|---|
| Single-scenario preview exists; published projections can already combine multiple approved scenarios. | `api/simulation.py:1` describes a single-scenario preview; `api/app.py:158-170` accepts one `scenario_id` or one `run_id`; `api/reconciliation.py:140-184` combines impacts and detects incompatibilities during publication. Add a read-only preview by reusing the publishing calculation, not by duplicating it. |
| Publication selection is restricted to the currently displayed page. | `web/nature30/routes.py:526-572` loads and validates a page; `web/nature30/templates/reconciliation.html` says only scenarios selected on that page are included. |
| The whole staff roster is loaded before search/filtering. | `api/app.py:356-384` queries and returns all employees for a department; `web/nature30/routes.py:267-287` consumes all teams; `web/nature30/static/app.js:74-94` filters rows already in the document. |
| Demo data is synthetic and seeded into an empty database. | `api/seed.py:10-45` builds the roster and 24-month baseline; `api/app.py:513-528` exposes `init-demo`. There is no Arrow, dbt, or external-source integration in Nature 30 today. |
| The sibling DQ/ELT project is a useful pattern, not a drop-in dependency. | `DBT-core_DQ_engine/engine/lanes/elt/extract.py:1-68` extracts PostgreSQL/Parquet data to Parquet using DuckDB; its config is strict YAML and dbt models are SQL. Although its `pyproject.toml:7` pins Python `>=3.12,<3.13`, the Nature 30 pipeline does not depend on it. The isolated pipeline uses Python 3.14 per the [dbt v1.12 compatibility matrix](https://docs.getdbt.com/faqs/Core/install-python-compatibility); the application stays on Python 3.15. |
| Local Docker services were already running. | Keep the regular stack running and its volumes untouched. Verification uses bounded one-off test containers; do not start a parallel application stack or run against real employee data. |

## Sprint backlog

| Order | Ticket | Priority | Points | Status | Outcome | Depends on |
|---:|---|---:|---:|---|---|---|
| 1 | [N30-S01 — Read-only composed projection preview](./N30-S01-composed-projection-preview.md) | P0 | 5 | Complete | Finance-only read-only preview reuses the publication calculation and is covered by API tests. | None |
| 2 | [N30-S02 — Cross-page stack/unstack UX](./N30-S02-stack-unstack-ux.md) | P0 | 5 | Complete | Browser-verified cross-page select/remove/clear and combined preview; publication confirmation was not submitted. | N30-S01 |
| 3 | [N30-S03 — Paginated staff directory for 300+ people](./N30-S03-paginated-staff-directory.md) | P0 | 5 | Complete | Browser-verified search and pagination over 300 synthetic people; mobile navigation no longer overflows the viewport. | None |
| 4 | [N30-S04 — Config-driven Arrow/dbt ingress slice](./N30-S04-configurable-elt-ingress.md) | P1 | 8 | Synthetic proof complete | Strict YAML, bounded Arrow/PostgreSQL batches, streamed DuckDB export, non-root container, and 300-row tests; live source integration is not approved. | None |

## Sprint 01 verification and release state

- Sprint 01 completion run: **148 API/web/security tests passed** on Python 3.15.2 in a one-off container capped at one CPU
  and 768 MiB; **11 ELT tests passed** in a bounded Python 3.14.11 container. The Python 3.14 ELT Docker run
  processed all 300 synthetic rows with one CPU, one DuckDB thread, and a 512 MiB DuckDB limit.
- Browser smoke checks verified cross-page scenario selection/removal/clear, a combined preview without
  publishing, unique roster search, page 2 of 300 staff results, and mobile layout at 375 CSS pixels with no
  document-level horizontal overflow.
- Compose configuration and all three Dockerfiles pass validation; the ELT image runs as UID/GID 10001.
  Existing Nature 30 services remained healthy; no application volumes were reset and no employee/salary
  records were read.
- `.github/workflows/ci.yml` now runs the full API/web/security suite, the separate Python 3.14 ELT suite, and
  container build checks. The Silver-to-Golden integration was added in Sprint 02. Hosted CI has not run because
  no commit or push was requested.
- No production CD/deployment is configured: source-owner/data-governance approval, approved real datasource,
  and a deployment target are still missing. Do not connect real HR/payroll data until those blockers are resolved.

**Capacity note:** 23 points is a proposal, not a known team velocity. Re-estimate before commitment. If capacity is
lower, keep S01–S03 and reduce S04 to a reviewed config/contract plus a small synthetic dry-run; do not silently
drop the Docker/resource guardrails.

## Sprint 02 — Named synthetic Finance/RH MDM demo

**Goal:** Give adopters realistic, synthetic HR and Finance sources, a Silver-to-Golden Arrow/dbt/DuckDB
reconciliation path, and a governed import boundary into the simulator. No real data/source integration or
deployment is included.

| Order | Ticket | Priority | Points | Status | Outcome | Depends on |
|---:|---|---:|---:|---|---|---|
| 1 | [N30-S05 — Named synthetic HR/Finance Silver-to-Golden pipeline](./N30-S05-named-synthetic-mdm-pipeline.md) | P1 | 8 | Done | Two 300-row synthetic sources, versioned MDM config, isolated Silver PostgreSQL via ADBC, Arrow readback, and checked-in dbt/DuckDB quality models. | None |
| 2 | [N30-S06 — Governed and idempotent Golden roster import API](./N30-S06-governed-golden-import-api.md) | P1 | 5 | Done | HR-only strict batch endpoint, atomic idempotent writes, audit/run provenance, and a manifest-validating HTTP importer. | N30-S05 |
| 3 | [N30-S07 — Isolated demo integration, CI, and operator guide](./N30-S07-demo-integration-ci-and-operations.md) | P1 | 3 | Done | Opt-in resource-capped Compose integration and CI assertion; operator, API, and architecture docs updated. | N30-S05, N30-S06 |

**Estimate:** 16 points, provisional. **Local verification:** 155 API/web/init-env tests and 18 pipeline tests
passed; the Compose demo built and ran 4 dbt models, produced 300 Golden rows, and had zero DQ/reconciliation
failures. The generated manifest/NDJSON contract was checked. All three CI Dockerfiles passed `docker build
--check`, and the `elt-demo` Compose profile parsed with an ephemeral placeholder. The normal app services
remained healthy; the demo stopped only its temporary Silver service.

**Release state:** workflow is configured but hosted GitHub CI has not run; no CD/deployment job exists or was
requested. No push, commit, image publication, or production import was performed. Keep the existing app and
database volumes untouched.

## Sprint 01 scope decisions and assumptions

- “Stack” means include multiple approved scenarios in one non-persistent projection preview; “unstack” means
  remove a selected scenario and recalculate. Publication remains an explicit, confirmed Finance action.
- Scenario stacking must work across list pages, not only within one page. The existing publication maximum of
  100 distinct scenario IDs remains unless a measured requirement justifies changing it.
- The requested “qd and sql” is interpreted as **declarative YAML configuration plus checked-in SQL/dbt models**.
  Do not add a runtime arbitrary-SQL editor or an unvalidated rule language.
- The first data-ingress proof uses synthetic data. No production source, schema, credentials, or legal basis has
  been supplied. The external connector and mapping must be reviewed with the owner before any live connection.
- Keep the Nature 30 web/API runtime and existing public workflow intact. The DQ/ELT sibling repo is a reference
  for contracts and patterns, not a runtime dependency; its tested Python range differs from Nature 30.
- The pipeline is opt-in and one-shot. It must not add an always-running worker or require a second permanent
  Docker stack.

## Out of scope for Sprint 01–02

- Connecting to a real HR/payroll/ERP datasource or handling personal data.
- Claiming compliance or certification for the nLPD/LIPAD, MCH2, payroll, or an organization's accounting plan.
- A complete multi-tenant product, all Swiss cantonal/municipal variants, or migrating all demo defaults into
  organization profiles.
- High availability, cloud deployment, large-scale benchmarking, or changes to the running Docker volumes.
- Unrequested sub-agent coordination. The owner explicitly requested coordination for Sprint 02.

## Next backlog after Sprint 02

1. Select and document the first real source, its read-only access contract, field ownership, retention, and
   authorization. Until then, keep all runs fixture-only.
2. Load versioned external snapshots into a canonical Nature 30 data model, preserve provenance, and make the
   simulator select a configured organization/profile instead of relying on `api/roster.py` demo constants.
3. Configure jurisdiction/account mappings (including MCH2-inspired mappings) and organization-specific
   projection rules without implying official accounting validation.
4. Add exports, import-run history, source freshness/quality visibility, and safe rollback.
5. Test larger realistic workloads and agree measurable page/API latency targets before optimizing.

## Product review follow-up (2026-12-11)

A full read-only review (product, Swiss fit, architecture, data engineering, correctness, security, UX, open
source, operations) rated the repository **demonstration-ready**. Fixed in the same pass, with tests:

| Finding | Fix |
|---|---|
| 🔴 Golden import rewrote `employees` but not `baseline`: every preview/publication then failed with 409 and all drafts went stale | `api/baseline.py` recomputes the reference of changed departments inside the import transaction (audit `baseline.refresh`); `GoldenImportRun.source_hash` persisted (migration 0005); `publication.baseline_current` flag and dashboard notice when a publication predates a roster change |
| 🟠 `compose.yaml` required `NATURE30_SILVER_PASSWORD` outside the `elt-demo` profile, breaking `docker compose up` on existing deployments | Variable now optional; PostgreSQL fails closed if the profile is started without it |
| 🟠 The documented `import_golden.py` command could not reach the API: Caddy routed `/api/*` to the web front (404); the tool's only test mocked `urlopen` | Caddy forwards exactly `POST /api/v1/roster/import` from `ADMIN_ALLOWED_IPS` to the API, every other `/api` path answers 404 (pinned by `tests/api/test_deployment.py`); verified end-to-end on the Docker stack |
| 🟠 On PostgreSQL the import failed with HTTP 500 after 100 rows: the seed inserts explicit ids (101…, 201…, 301…) and never moved the `employees` sequence, so new rows collided with id 101; SQLite tests could not see it | `align_sequences` in `api/seed.py` and migration `0006`; 300-row import verified on the Docker stack (349 people, baselines = Σ costs) |
| 🟡 First hosted CI run: the Silver-to-Golden job failed with `PermissionError` because Docker on Linux creates the `.test-data/demo` bind mount as root while the pipeline runs as UID 10001 (never seen on Windows) | Workflow pre-creates a writable directory; README documents the Linux prerequisite |
| 🟠 No licence / governance files | `LICENSE` (Apache-2.0), `NOTICE`, `SECURITY.md`, `CONTRIBUTING.md` |
| 🟡 Logout left the Keycloak SSO session open | RP-initiated logout with `id_token_hint` and return to `/login` |
| 🟡 Demo impersonation absent from the durable audit | `POST /api/v1/identity/simulations` (`identity.simulate` / `identity.restore` under the admin's subject); a switch that cannot be audited is cancelled |
| 🟡 Manifest `quality_checks` were constant zeros | Measured per-rule counts from `demo_roster_quality` |
| 🟡 Retirement scenarios accepted a mid-month start, contrary to the specification | API and form enforce the 1st of the month |
| ⚪ Liveness-only healthcheck, empty-database publish returned 500, dead JavaScript, dashboard overflowed at 375 px | `/ready` with `SELECT 1` (Compose healthcheck), 409 with guidance, removed, grid track `minmax(0, 1fr)` so the monthly table scrolls inside its card |
| Documentation | AVS 21 cohorts, employer-charge components (2026), MCH2 305 sub-accounts, LIPAD/RIPAD status, eCH-0059 and Romansh scope |

Remaining backlog from the review, in dependency order: organisation profile (charges by year, reference-age rule,
horizon, caps, labels) instead of constants; one Golden schema shared by the generic ELT path and the import API,
with a data-driven source configuration; Blueprint split of `api/app.py`; i18n extraction (FR → DE/IT, Romansh by
owner decision); digest-pinned images and hash-locked requirements; retention/purge, import rollback snapshot and
backup-restore drill before any real data.

## Sprint ceremonies and Definition of Done

- **Planning:** owner confirms user-facing priorities, source assumptions, and capacity; engineers split or
  re-estimate tickets before starting.
- **Daily status:** report ticket state, evidence, blockers, and whether Docker/resource constraints remain met.
- **Review:** demonstrate add/remove/compose/confirm, 300-person pagination, and the synthetic pipeline run.
- **Retro:** record what changed, test results, resource use, and unresolved external-source decisions in the
  sprint status (not in `tasks/lessons.md` unless the owner asks to maintain that Aria-specific file).
- A ticket is done only when its focused tests pass, existing behavior and authorization are preserved, docs and
  API contracts are updated, and no secret or real-person data was added.
- Docker-backed verification is opt-in after checking current services. Never use `docker compose down -v`.

