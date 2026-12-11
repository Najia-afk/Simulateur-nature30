# N30-S02: Cross-page stack/unstack UX

**Epic:** N30-E1 — Scenario composition | **Priority:** P0 | **Points:** 5 | **Sprint:** 01

## Problem

Finance can select scenarios only from the current page. The reconciliation page states that other pages are
excluded, and `_reconciliation_checked_page()` rejects selected IDs not present on that page
(`web/nature30/routes.py:526-572`; `web/nature30/templates/reconciliation.html`). This makes a full stack
unreliable as the approved scenario list grows.

## Root cause

The current form posts one page offset and a list of IDs; the server stores pending confirmation only after
checking those IDs against that page. There is no persistent, server-validated composition selection or
combined read-only preview.

## Fix — before/after behavior contract

| Before | After |
|---|---|
| A user chooses scenarios on one page; changing pages loses the selectable set. | Finance can add and remove approved scenarios across pages; a visible selection summary remains available while paging/filtering. |
| Confirmation displays the selected page's scenario list only. | A separate preview shows the composed totals and conflicts before the existing explicit confirmation step. |
| Unselected scenarios on other pages are implicitly out of scope. | The exact selected ID set is revalidated at preview and confirmation; changed or no-longer-approved items require the user to refresh/reselect. |

Implementation files to inspect/update: `web/nature30/routes.py:526-645`,
`web/nature30/templates/reconciliation.html`, `web/nature30/templates/reconciliation_confirm.html`,
`web/nature30/templates/reconciliation_result.html`, `web/nature30/static/app.js`,
`web/nature30/api.py`, and `tests/web/test_reconciliation_web.py`. Reuse N30-S01's API contract.

## Acceptance criteria

- Selection persists across at least three pages and can be removed (“unstacked”) before preview.
- The page clearly shows selected count, selected scenario names/departments, combined impact, and conflicts;
  no scenario is published before explicit confirmation.
- Scenario IDs are stored/validated server-side, bounded to 100, and revalidated for status and source state
  before publication. Forged, duplicate, stale, unauthorized, or changed selections are rejected.
- Existing baseline-only publication remains explicit; CSRF, XSS escaping, replay protection, and uncertain
  result messaging remain intact.
- A user can return to the approved list after preview without unintentionally publishing or silently clearing
  a valid selection.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | Yes | UI selection is not authorization; API rechecks every ID. |
| 2 | Secrets outside source/config | Yes | No sensitive selection data or tokens in client-visible URLs. |
| 3 | Validated config contract | Yes | No ad hoc scenario formulas in JavaScript/templates. |
| 4 | Bounded local/Docker verification | Yes | Run web tests; do not launch another service stack. |
| 5 | Generic/open-source behavior | Yes | Use API-provided labels and do not hardcode the demo departments. |
| 6 | Synthetic data / privacy | Yes | Do not expose salary data beyond existing API/role behavior. |

## Dependencies

N30-S01 — the combined preview endpoint and shared calculation contract must be available.

## Verification

```powershell
python -m pytest -q tests/web/test_reconciliation_web.py tests/web/test_web.py
```

**Expected:** all selected web tests pass, including new cross-page add/remove, preview, stale-selection,
confirmation, CSRF, and no-publication-before-confirmation cases.

## Prompt for agent

You are implementing N30-S02 in Nature 30. Read the overview and N30-S01 ticket first, then `web/README.md`,
the reconciliation routes/templates/API helper, `web/nature30/static/app.js`, and
`tests/web/test_reconciliation_web.py`. Check the current worktree before editing.

1. Keep the approved scenario list paginated, but make the selected stack persist safely across pages.
2. Implement add/remove actions with server-side validation and a clear selected-state summary.
3. Call N30-S01 for the non-persistent combined preview; render conflicts and impact without publishing.
4. Preserve explicit confirmation, CSRF, escaping, role checks, revalidation, and uncertain-result handling.
5. Add focused tests covering multi-page state, unstacking, changed state, and no side effects before confirm.
6. Run the verification command and report exact results.

Obey all six constraints above. Do not use real employee data, change Docker volumes, or make publication
automatic.

