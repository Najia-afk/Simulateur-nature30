# N30-S03: Paginated staff directory for 300+ people

**Epic:** N30-E2 — Scalable UX | **Priority:** P0 | **Points:** 5 | **Sprint:** 01

## Problem

The employee endpoint queries every employee and returns all members grouped by team
(`api/app.py:356-384`). The staff page loads the entire response (`web/nature30/routes.py:267-287`), and
JavaScript filters only rows already rendered (`web/nature30/static/app.js:74-94`). This is acceptable for the
49-person demo but does not demonstrate a paginated workflow for 300 people.

## Root cause

Pagination and search are absent from the employee API/client contract; rendering and filtering are entirely
client-side. Department totals are derived from the same complete payload, so pagination must separate
whole-department aggregates from the current page's rows.

## Fix — before/after behavior contract

| Before | After |
|---|---|
| One request returns all employees for a department. | A bounded page request returns a stable slice plus total count and next/previous navigation metadata. |
| Search and retirement filtering inspect only browser-loaded rows. | Search and supported filters run server-side and retain their state through pagination. |
| Totals are calculated from all loaded teams/members. | Authorized department totals remain whole-department aggregates, independent of page/filter; row-level salary fields remain permission-gated. |

Implementation files to inspect/update: `api/app.py:356-384`, `api/README.md`,
`web/nature30/api.py:employees()`, `web/nature30/routes.py:267-287`,
`web/nature30/templates/staff.html`, `web/nature30/static/app.js`, and
`tests/api/test_roles_roster.py`, `tests/web/test_web.py`.

## Acceptance criteria

- The API uses a documented, bounded page size (default 50, maximum 100) and deterministic ordering; a page
  never returns the full roster when more rows exist.
- Search is applied before pagination. Pagination metadata supports forward/back navigation without losing
  department, search, or retirement filters.
- Whole-department headcount/ETP and salary-visible aggregates are accurate on every page; unauthorized roles
  never receive salary fields or aggregates.
- A synthetic fixture of at least 300 employees verifies first/middle/last pages, filtered counts, stable
  navigation, and no duplicates or omissions.
- The accessible UI exposes page state and result counts to assistive technology; small demo rosters remain
  usable with the same page component.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | Yes | Apply authorization before querying and retain salary field filtering. |
| 2 | Secrets outside source/config | Yes | No credentials are needed for pagination. |
| 3 | Validated config contract | Yes | Keep page/filter parameters strictly parsed and capped. |
| 4 | Bounded local/Docker verification | Yes | Use generated synthetic rows and normal tests; no load test or extra stack. |
| 5 | Generic/open-source behavior | Yes | Do not assume a fixed roster size, team count, or department name. |
| 6 | Synthetic data / privacy | Yes | Use synthetic 300-person fixtures only; preserve field minimization. |

## Dependencies

None. Can be implemented in parallel with N30-S01/S02 if API file ownership is coordinated.

## Verification

```powershell
python -m pytest -q tests/api/test_roles_roster.py tests/web/test_web.py
```

**Expected:** all selected tests pass, including new 300-person pagination, search, aggregate, and role-visibility
cases. No manual browser-only check is a substitute for the API pagination tests.

## Prompt for agent

You are implementing N30-S03 in Nature 30. Read the overview and ticket, `api/README.md`, the employee endpoint
and serialization logic in `api/app.py`, `web/README.md`, `web/nature30/api.py`, the staff route/template/JS,
and the two named test files. Inspect existing branch changes before editing.

1. Define a strict page/search/filter contract and document defaults, caps, ordering, and response shape.
2. Query only the authorized page; compute exact authorized department-level aggregates without relying on the
   current page's rows.
3. Keep salary fields and salary aggregates behind the same API permission check used today.
4. Add a generated synthetic dataset with at least 300 people and verify all page boundaries and filters.
5. Implement accessible page controls and retain filter parameters in navigation.
6. Run the verification command and report exact test results.

Obey all six constraints above. Do not use a production roster, unbounded response, or browser-only security
check.

