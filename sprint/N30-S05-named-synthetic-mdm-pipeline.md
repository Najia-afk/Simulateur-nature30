# N30-S05: Named synthetic HR/Finance Silver-to-Golden pipeline

**Epic:** N30-E3 — Modular data engineering | **Priority:** P1 | **Points:** 8 | **Sprint:** 02 | **Status:** Done

## Problem

The N30-S04 fixture proves generic roster movement but uses generic job titles and has no separate HR and Finance
sources to demonstrate master-data matching, field ownership, or payroll reconciliation. Open-source adopters
need a realistic, safe example they can adapt without connecting real employee data.

## Root cause

The existing starter contract still allows only five canonical fields (`data_pipeline/config.py:11-17`), while
its operator documentation describes one Parquet roster (`README.md:111`). It has no declared source-match key
or conflict policy for separate HR and Finance records.

## Fix

**Before** — the generic ingress contract:

```python
CANONICAL_TYPES = {
    "person_id": "string",
    "department": "string",
    "job_title": "string",
    "fte": "number",
    "is_manager": "boolean",
}
```

**After** — separate source mappings and explicit MDM ownership in `configs/demo_sources.json:41-54`:

```json
"mdm_policy": {
  "match_key": "matricule",
  "employee_master_source": "hr_directory",
  "employee_master_model": "stg_demo_hr",
  "compensation_source": "finance_payroll",
  "compensation_model": "stg_demo_finance",
  "conflict_action": "reject"
},
"silver": {
  "kind": "adbc_postgres",
  "dsn_env": "NATURE30_SILVER_DSN",
  "schema": "nature30_silver"
}
```

| Before | After |
|---|---|
| One generic 300-row Parquet fixture and one-source mapping. | Two 300-row, clearly synthetic named sources with intentionally different schemas and stable `SYN-####` match keys. |
| No master-data rule for source ownership or cross-source disagreement. | Versioned JSON declares HR as workforce master, Finance as compensation master, key reconciliation, and checked-in dbt DQ rules. |
| No dedicated Silver or ADBC flow. | Opt-in pipeline loads raw Arrow/Parquet batches into isolated Silver PostgreSQL through ADBC, reads Silver back as Arrow, and creates Golden NDJSON through DuckDB/dbt. |

Implementation: `configs/demo_sources.json`, `data_pipeline/demo_sources/`, `data_pipeline/demo_config.py`,
`data_pipeline/connectors.py`, `data_pipeline/demo_pipeline.py`, and `data_pipeline/models/*demo*.sql`.
Unmatched keys, duplicate source keys, inconsistent department/team/title, invalid CHF salary/activity, and
invalid employment dates fail quality checks; the pipeline never reaches the app database.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | ✅ | Pipeline has no app network or database access. |
| 2 | Secrets outside source/config | ✅ | Silver DSN is environment-injected; config stores only the environment variable name. |
| 3 | Validated config and checked-in SQL | ✅ | Strict versioned JSON; SQL models are allowlisted; no runtime SQL editor. |
| 4 | Bounded local/Docker verification | ✅ | Dedicated opt-in services, 0.75 CPU, 768 MiB container, one DuckDB thread and 512 MiB DuckDB limit. |
| 5 | Generic/open-source design | ✅ | Field mappings and supported quality bounds are explicit; no real canton/source integration is claimed. |
| 6 | Synthetic data / privacy | ✅ | Both source files contain generated fictitious records only. |

## Dependencies

None. N30-S06 consumes this pipeline's Golden manifest and NDJSON contract.

## Verification

```powershell
docker run --rm --user 0 -e PYTHONDONTWRITEBYTECODE=1 -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 -v C:\git\Simulateur-nature30:/workspace -w /workspace --entrypoint sh nature30-demo-elt:latest -ec "python -m pip install --no-cache-dir pytest==9.2.0 >/dev/null && PYTHONPATH=/workspace python -m pytest -q -p no:cacheprovider tests/data_pipeline"
.\scripts\run_demo_elt.ps1
```

**Expected:** all pipeline tests pass; the isolated Compose run reports 300 source/output rows, one DuckDB thread,
512 MiB DuckDB, and a Golden manifest with all DQ/reconciliation counts zero. The generated run folder contains
300 NDJSON rows; the Silver service is stopped after the run.

## Prompt for agent

Read `README.md`, `ARCHITECTURE.md`, this ticket, `configs/demo_sources.json`,
`data_pipeline/demo_config.py`, `data_pipeline/connectors.py`, `data_pipeline/demo_pipeline.py`, and
`data_pipeline/models/`. Use only the checked-in fictional Finance/RH sources.

1. Keep the JSON schema strict and versioned; only name checked-in dbt models and supported rules.
2. Keep the Silver DB isolated from app networks and secrets outside the config.
3. Use Arrow batches and bounded DuckDB/dbt settings; do not introduce a permanent worker.
4. Do not fetch or connect a real source. Preserve existing generic N30-S04 behavior.
5. Run the two verification commands above and report row counts and DQ output.

Constraints 1–6 all apply as specified in the table. Stop if a source-owner approval or any real personal data
would be required.
