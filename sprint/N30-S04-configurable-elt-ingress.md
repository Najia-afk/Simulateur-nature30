# N30-S04: Config-driven Arrow/dbt ingress slice

**Epic:** N30-E3 — Modular data engineering | **Priority:** P1 | **Points:** 8 | **Sprint:** 01

## Problem

Nature 30 currently generates synthetic organizations, people, and baselines from Python
(`api/seed.py:10-45`, `api/app.py:513-528`). It has no datasource connector, Arrow/Parquet landing contract,
dbt project, or validated data-source/rule configuration. That prevents an open-source adopter from adapting
the simulator to an external source without editing demo-specific application code.

## Root cause

The current data bootstrap is a demo seed, not a pipeline. The sibling DQ/ELT project offers relevant patterns:
strict YAML configuration, read-only PostgreSQL/Parquet extraction to Parquet, DuckDB memory/thread caps, and
generated dbt SQL. Its Python 3.12 range is a sibling-project constraint, not a dependency of this isolated
pipeline. Use Python 3.14 because the official dbt v1.12 compatibility matrix lists it, while keeping the
Nature 30 web/API runtime on Python 3.15.

## Fix — before/after behavior contract

| Before | After |
|---|---|
| Demo data is created by application-specific Python seed constants. | Add a separate, opt-in pipeline slice with a strict versioned YAML config, a synthetic source fixture, and a documented canonical Arrow/Parquet output contract. |
| No external-source boundary or SQL rule path exists. | Demonstrate a read-only source adapter boundary, Arrow/Parquet landing, and checked-in dbt SQL models/tests driven by validated configuration. |
| App and pipeline dependencies would otherwise share one Python environment. | Keep dbt/ELT dependencies out of the web/API images; run the pipeline only as a bounded one-shot Docker profile/command. |

Implementation area: add a clearly isolated pipeline directory/project and tests; update root docs and
`compose.yaml` only for an opt-in one-shot profile. Before choosing exact package versions, verify supported
Python ranges and Docker image compatibility. Use `DBT-core_DQ_engine/engine/lanes/elt/extract.py`,
`engine/core/config.py`, `configs/example/customer.yml`, `engine/lanes/elt/render.py`, and
`configs/runtime.yml` as local reference patterns only.

## Acceptance criteria

- A strict YAML schema validates version, source kind/location, source-to-canonical field mapping, supported
  rule identifiers/parameters, and selected dbt models; unknown fields/rules fail explicitly.
- Config and SQL contain no passwords, DSNs with credentials, employee data, or user-supplied executable SQL.
  Connection secrets are read from environment variables, and source access is read-only.
- A synthetic fixture flows through Arrow/Parquet and dbt SQL to a documented canonical projection/roster
  shape; row counts and required fields are checked. Include a repeatable dry-run/validate command.
- Parquet reads and landing writes use bounded batches; PostgreSQL extraction uses a read-only server-side
  cursor with a 1,000-row fetch size. Export the dbt result without materializing the full result in Python.
- The pipeline does not modify the live Nature 30 application database in this sprint. Production import,
  source-specific schema discovery, and real credential setup remain blocked pending source-owner approval.
- Pipeline runtime is Python 3.14, isolated from Python 3.15 web/API images, and has explicit limits: one job at a time,
  at most 1 CPU/thread, DuckDB memory limit no greater than 512 MiB, container limit no greater than 768 MiB,
  bounded temporary storage, and no always-on worker. Document how to run it without starting a second stack.
- Tests use synthetic records, include a 300-person fixture, validate config failures and deterministic output,
  and do not require a live external database.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | Yes | This slice does not bypass the API or write directly to production tables. |
| 2 | Secrets outside source/config | Yes | DSNs are environment-injected; YAML examples use variable names only. |
| 3 | Validated config contract | Yes | Strict schema, closed rule list, versioning, and checked-in SQL only. |
| 4 | Bounded local/Docker verification | Yes | One-shot profile, one job, 768 MiB container/512 MiB DuckDB maximum; no parallel stack. |
| 5 | Generic/open-source behavior | Yes | Canonical contract and mappings are reusable; avoid Swiss-specific assumptions in the engine. |
| 6 | Synthetic data / privacy | Yes | Fixture-only. Real HR/payroll data is expressly out of scope until approved. |

## Dependencies

None for the isolated proof of concept. Production application ingestion must be a later ticket, after the
owner names the first source and confirms its governance/access contract.

## Verification

```powershell
py -3.14 -m pytest -q tests/data_pipeline
docker compose --profile elt run --rm --no-deps pipeline validate --config /configs/demo.yml
docker compose --profile elt run --rm --no-deps pipeline run --config /configs/demo.yml --input /tests/fixtures/people_300.parquet --work-dir /work --lock-dir /lock
```

**Expected:** all pipeline tests pass; validation prints a success result for `configs/demo.yml`; the one-shot
run reports 300 synthetic input/output records, expected canonical columns, and the configured memory/thread
limits. The pipeline exits without changing Nature 30 application tables. The `pipeline` service, profile,
config, fixture, and CLI are deliverables of this ticket; do not run these commands until those files exist.

## Prompt for agent

You are implementing N30-S04 in Nature 30. Read the overview and ticket, `README.md`, `ARCHITECTURE.md`,
`compose.yaml`, `api/seed.py`, and the referenced sibling ELT files. Confirm the current worktree and running
Docker services before any container action. The sibling repo is read-only reference material, not a package
dependency.

1. Specify the canonical output contract and a strict, versioned YAML config for a small synthetic source.
2. Implement the smallest isolated source-to-Arrow/Parquet-to-dbt SQL vertical slice; favor the sibling repo's
   safe patterns, but independently pin compatible dependencies.
3. Keep source access read-only and credentials in environment variables; never connect to a live source or
   load the app database.
4. Add a 300-person fixture, schema/config error tests, deterministic output assertions, and the documented
   validate/run CLI.
5. Add only an opt-in, one-shot Compose profile with the specified memory/thread/temp-storage limits. Never
   change or reset existing volumes or add an always-running worker.
6. Update the Nature 30 architecture and setup docs with the new boundary, known limitations, and local run
   procedure.
7. Run focused non-Docker tests first. Run the opt-in Compose checks only after confirming available host
   resources and that the existing Nature 30 stack will not be restarted or overloaded. Report exact resource
   settings and actual results.

Obey all six constraints above. If the expected Python/dbt versions cannot satisfy the runtime boundary within
the limits, stop at a documented compatibility blocker instead of weakening the caps or modifying application
runtime dependencies.

