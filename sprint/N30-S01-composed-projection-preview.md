# N30-S01: Read-only composed projection preview

**Epic:** N30-E1 — Scenario composition | **Priority:** P0 | **Points:** 5 | **Sprint:** 01

## Problem

Users can preview one scenario, but cannot preview a stack of scenarios before publication. The projection
endpoint accepts either one `scenario_id` or one `run_id` (`api/app.py:158-170`). Publishing already combines
scenario impacts and checks conflicts/negative amounts (`api/reconciliation.py:118-184`), but that path creates
or replays a publication rather than serving a read-only draft preview.

## Root cause

`api/simulation.py:1` explicitly defines a single-scenario preview. The combination logic is embedded in
`publish()` (`api/reconciliation.py:140-184`), so no reusable, non-persistent calculation contract is available.
Implementing a second formula in the new endpoint risks preview/publication drift.

## Fix — before/after behavior contract

| Before | After |
|---|---|
| `GET /api/v1/projections` previews one scenario or reads one publication. | Add a validated, read-only composition request accepting a department and zero or more distinct approved scenario IDs within the caller's authorized scope. |
| Combined impacts and conflicts are evaluated only in the publication path. | Extract/reuse one calculation path for preview and publication; return monthly nature 30 / external impacts, totals, and actionable conflict codes without writing a run, audit publication event, or changing publication state. |
| Existing single-scenario preview and publication behavior are established contracts. | Preserve those contracts and their status/error semantics. Empty selection explicitly means baseline-only preview. |

Implementation files to inspect/update: `api/app.py`, `api/reconciliation.py`, `api/simulation.py` if a shared
calculation boundary belongs there, `api/README.md`, `tests/api/test_api.py`, and
`tests/api/test_reconciliation.py`.

## Acceptance criteria

- A multi-scenario preview returns the same monthly totals the equivalent publication would calculate.
- Overlapping person/month scenarios, stale source hashes, unauthorized department IDs, duplicate IDs, malformed
  IDs, and a negative combined amount are rejected with explicit existing-style API errors.
- Empty selection previews the baseline.
- Preview leaves `PublicationState`, `ReconciliationRun`, `PublishedProjection`, and publication audit history
  unchanged.
- Existing publish idempotency, source-hash validation, conflict detection, and current single-scenario preview
  tests continue to pass.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | Yes | Check the user's effective permission for every requested department/scenario in the API. |
| 2 | Secrets outside source/config | Yes | Do not add credentials or tokens to preview payloads/logs. |
| 3 | Validated config contract | Yes | This ticket does not add runtime-configurable formulas or arbitrary SQL. |
| 4 | Bounded local/Docker verification | Yes | Focused SQLite-backed tests first; no additional stack or load test. |
| 5 | Generic/open-source behavior | Yes | Keep calculation independent of demo department names and synthetic IDs. |
| 6 | Synthetic data / privacy | Yes | Use the existing synthetic fixtures; return only authorized projection data. |

## Dependencies

None. N30-S02 depends on this endpoint before it can show a stack preview.

## Verification

```powershell
python -m pytest -q tests/api/test_reconciliation.py tests/api/test_api.py
```

**Expected:** all selected API tests pass, including new cases proving combined preview parity and no
publication-side writes. Test count may change as focused cases are added.

## Prompt for agent

You are implementing N30-S01 in Nature 30. Read `README.md`, `ARCHITECTURE.md`, `SPECIFICATIONS.md`,
`api/README.md`, `api/app.py` around `/api/v1/projections` and `/api/v1/reconciliations`,
`api/reconciliation.py` around `_conflicts()` and `publish()`, `api/simulation.py`, and the two verification
test files. First inspect the current branch and worktree; preserve unrelated changes.

1. Define a read-only composition API contract and document it in `api/README.md`.
2. Refactor the calculation only as needed so preview and publication share the same validated combination
   behavior; do not create a publication or change audit state from preview.
3. Enforce caller permissions, department scope, scenario approval/source freshness, uniqueness, and the
   existing 100-ID limit at the API boundary.
4. Add focused tests for baseline-only, multi-scenario parity, conflict/negative/stale rejection, forbidden
   scope, and unchanged publication state.
5. Run the verification command and report actual output and changed files.

Obey all six constraints above. Do not start/restart Docker or connect to a real datasource for this ticket.

