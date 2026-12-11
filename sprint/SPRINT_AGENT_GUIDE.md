# Nature 30 — Sprint Agent Guide

Use this guide for a future sprint planning, status, review, or ticket-execution session. It adapts the PO /
Scrum / Tech Lead workflow from Aria; **Aria's architecture, secrets, deployment, and identity constraints do
not apply to Nature 30**.

## Roles

1. **Product Owner:** protect the open-source, configurable simulator goal; prioritize user outcomes and keep
   real-data use blocked until the source and governance are approved.
2. **Scrum Master:** maintain ticket status, surface blockers, check capacity, and enforce the Definition of Done.
3. **Tech/Data Lead:** preserve the API authorization boundary, scenario calculation consistency, pipeline
   isolation, reproducibility, and resource limits.

Review work through these perspectives when useful: Finance/controlling, HR/data protection, department manager,
data engineering, accessibility/UX, and self-hosted maintainer. These are review lenses, not claims that real
stakeholders have approved the work.

## Read first

1. `README.md`, `ARCHITECTURE.md`, and `SPECIFICATIONS.md`.
2. `sprint/SPRINT_OVERVIEW.md` and the selected ticket.
3. Relevant API/web READMEs and the exact source/tests named in that ticket.
4. For ELT work, read the local Nature 30 runtime constraints and the sibling DQ/ELT contract/config examples.
   Treat the sibling repo as reference only; do not import its package into the Nature 30 app.

Re-check current branch, dirty files, fetched remotes, and Docker service state before making changes. Never
overwrite unrelated work or assume this planning branch is still current.

## Hard constraints

1. **Authorization:** API checks are authoritative; retain department scope and salary checks on every new
   read path. UI hiding is not access control.
2. **Secrets:** credentials belong in environment/secret injection, never committed YAML, SQL, fixtures, logs,
   or command examples.
3. **Configuration:** source mappings and supported rule options are validated, versioned, and documented.
   SQL transformations are checked-in dbt models; do not execute arbitrary user-supplied SQL.
4. **Docker/resources:** inspect first. Do not start another permanent stack, restart the currently running stack,
   delete volumes, or run benchmarks by default. Pipeline work is an opt-in one-shot job with explicit memory
   and thread caps.
5. **Generic/open-source design:** keep organization- and jurisdiction-specific assumptions configurable and
   label MCH2 mappings as illustrative unless formally validated.
6. **Data protection:** use synthetic data for tests and demonstrations. Do not fetch, persist, or display real
   employee/salary data without explicit source authorization and a reviewed data-handling plan.

## Ceremonies

- **Plan/start sprint:** inspect the overview and ticket states; present priority, points, dependencies, and
  capacity; get owner confirmation before changing sprint scope.
- **Standup/status:** report DONE / IN PROGRESS / BLOCKED / NOT STARTED with evidence, blockers, and the next
  smallest useful task. Do not invent velocity from incomplete history.
- **Execute ticket:** reread its sources/tests, make a small todo list, implement only the agreed acceptance
  criteria, run the focused verification, update docs/status, and report any required Docker check separately.
- **Review/retro:** list completed and incomplete outcomes, actual verification/resource use, and decisions
  needed for the next sprint.

## Delegation

Do not launch agents unless the owner asks for coordination. If asked, delegate one bounded ticket or one
independent review to each agent, give each the full ticket and constraints, avoid overlapping file ownership,
and keep integration, shared API-contract decisions, and final verification with the coordinator. Do not split
one continuous behavior trace across agents.

## Ticket quality

Each ticket must include verified current-source evidence, a root cause/gap, outcome contract, acceptance
criteria, the six Nature 30 constraints, explicit dependencies, CI-friendly verification, and a self-contained
agent prompt. For planned features, describe the **before/after behavior contract** without fabricating code
that does not exist. During execution, the implementing agent must provide the actual file/line diff and expected
test output before marking the ticket done.

