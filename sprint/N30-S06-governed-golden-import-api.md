# N30-S06: Governed and idempotent Golden roster import API

**Epic:** N30-E3 — Modular data engineering | **Priority:** P1 | **Points:** 5 | **Sprint:** 02 | **Status:** Done

## Problem

The application has a read-only employee roster API but no supported handoff from validated Golden output into
the simulator. Writing from the ELT container into the application database would bypass authentication,
authorization, audit, and validation.

## Root cause

Before this ticket, the original API exposed only `GET /api/v1/employees` (`HEAD:api/app.py:356-358`); there
was no import permission or run record. The current delivery adds the POST handler at `api/app.py:557`, the HR
grant at `api/permissions.py:30`, and the unique run record at `api/models.py:152`.

## Before/after (verified code)

**Before** — roster was read-only:

```python
@app.get("/api/v1/employees")
@require_identity
def employees():
    department_id = positive_id(request.args.get("department_id"))
```

**After** — import is a separately authorized API operation:

```python
@app.post("/api/v1/roster/import")
@require_identity
def import_golden_roster():
    if scope("roster:import") is None:
        return error("forbidden", 403)
```

The request, replay, and size limits are documented at `api/README.md:49` and enforced in the handler.

## Fix

| Before | After |
|---|---|
| Pipeline and API have no ingestion boundary. | A separate HTTP import endpoint accepts a strict Golden v1 payload and synthetic-only identifiers. |
| No import permission or replay protection. | HR alone receives `roster:import`; run UUID plus canonical content hash provides atomic idempotent replay. |
| No import provenance in the application. | Migration `0004` records actor, run ID, content hash, count, and timestamp; an audit event is committed with the roster update. |
| No operator handoff. | `scripts/import_golden.py` validates manifest/NDJSON and sends one authenticated HTTPS request using a process-environment Bearer token. |

The endpoint caps requests at 8 MiB and 10,000 rows, validates all values and team ownership before mutation,
updates only `SYN-`/`DEMO-` matricules, derives employer cost server-side, and does not log the roster or salary
values. It never grants business access to the demo `admin` role or modifies Keycloak login identities.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | ✅ | HR-only permission checked on every import; no UI-only gate. |
| 2 | Secrets outside source/config | ✅ | Bearer token is environment-only; payload and logs do not contain credentials. |
| 3 | Validated config and checked-in SQL | ✅ | Closed JSON payload; the API does not execute source SQL. |
| 4 | Bounded local/Docker verification | ✅ | 8 MiB/10,000-row API bounds; tested on SQLite and Docker app runtime. |
| 5 | Generic/open-source design | ✅ | Versioned Golden contract with stable synthetic keys; organization/team mapping must be reviewed. |
| 6 | Synthetic data / privacy | ✅ | API tests and demo files contain fictitious records only. |

## Dependencies

N30-S05 must define and validate the Golden v1 manifest/row contract before this endpoint is used.

## Verification

```powershell
docker run --rm --user 0 -v C:\git\Simulateur-nature30:/workspace -w /workspace --entrypoint sh nature30-api:latest -ec "python -m pip install --no-cache-dir -r requirements-test.txt >/dev/null && PYTHONPATH=/workspace python -m pytest -q -p no:cacheprovider tests/api/test_golden_import.py tests/api/test_golden_import_tool.py"
```

**Expected:** authentication and role checks, invalid-batch atomicity, 300-row import, salary calculation,
audit/run persistence, same-content replay, and changed-content conflict tests pass. No request is sent to the
running application stack.

## Prompt for agent

Read `api/README.md`, `api/app.py`, `api/auth.py`, `api/permissions.py`, `api/models.py`, the latest migration,
`scripts/import_golden.py`, and both Golden import test files.

1. Keep the import path behind verified Bearer identity and the `roster:import` permission.
2. Validate the complete batch before writes; reject unknown fields, non-synthetic IDs, invalid teams, and
   invalid numeric/date values.
3. Preserve atomic transaction and run/hash idempotency. Never connect from ELT directly to the app database.
4. Keep logs free of names, salaries, request body, and tokens.
5. Run the verification command above and report each authorization and replay outcome.

Constraints 1–6 all apply as specified in the table. Do not deploy or import real data.
