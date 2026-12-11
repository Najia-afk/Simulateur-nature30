# N30-S07: Isolated demo integration, CI, and operator guide

**Epic:** N30-E3 — Modular data engineering | **Priority:** P1 | **Points:** 3 | **Sprint:** 02 | **Status:** Done

## Problem

The source-to-Golden pipeline and API import could otherwise be tested only in isolation. Operators also need a
safe, reproducible local command and clear boundaries between Silver, Golden files, and the application DB.

## Root cause

The N30-S04 profile is intentionally networkless and cannot connect to Silver. There was no separate internal
network or CI integration job proving the two-source MDM demonstration through PostgreSQL, ADBC, Arrow, dbt,
and DuckDB. The original pipeline remains networkless (`compose.yaml:254`); the dedicated services and network
are at `compose.yaml:265-327`, and the CI integration job is at `.github/workflows/ci.yml:64-81`.

## Before/after (verified Compose boundary)

**Before** — the generic pipeline has no network access:

```yaml
profiles: [elt]
network_mode: none
```

**After** — Silver and the demo pipeline share only their internal network:

```yaml
silver-demo:
  profiles: [elt-demo]
  networks: [elt_silver]

pipeline-demo:
  profiles: [elt-demo]
  networks: [elt_silver]
  depends_on:
    silver-demo:
      condition: service_healthy
```

## Fix

| Before | After |
|---|---|
| Existing `elt` profile has no database network. | New opt-in `elt-demo` profile places only Silver and pipeline on an internal network; app services are not dependencies. |
| No local end-to-end command or durable result contract. | `scripts/run_demo_elt.ps1` generates a process-only Silver password, runs the pipeline, stops Silver, and retains synthetic Golden files for explicit review. |
| CI covers unit tests and image builds only. | CI runs the same Compose-based demo and asserts 300 Golden rows and zero quality violations. |
| No governed next step for demo import. | README/API/architecture/sprint docs explain the HR Bearer import and clearly state there is no CD target or production source approval. |

Silver is memory-backed and removed at stop; the pipeline has 0.75 CPU, 768 MiB RAM/swap, one DuckDB thread,
512 MiB DuckDB memory, and bounded tmpfs. The output folder is ignored by Git.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | API authorization and department scope | ✅ | CI pipeline cannot reach the API or application database. |
| 2 | Secrets outside source/config | ✅ | The local helper creates an ephemeral password; CI's `.env` is generated on an isolated runner. |
| 3 | Validated config and checked-in SQL | ✅ | CI verifies the same checked-in JSON and dbt model allowlists as local runs. |
| 4 | Bounded local/Docker verification | ✅ | Opt-in only; capped resources; stops the temporary Silver container without touching app services or volumes. |
| 5 | Generic/open-source design | ✅ | Connector and plugin boundaries documented; no vendor driver or deployment host is assumed. |
| 6 | Synthetic data / privacy | ✅ | Integration job uses checked-in generated records only. |

## Dependencies

N30-S05 and N30-S06 provide the pipeline and authorized API contract.

## Verification

```powershell
$env:NATURE30_SILVER_PASSWORD = [guid]::NewGuid().ToString("N")
docker compose --profile elt-demo config --quiet
if ($LASTEXITCODE -ne 0) { throw "Compose configuration failed" }
Remove-Item Env:NATURE30_SILVER_PASSWORD
.\scripts\run_demo_elt.ps1
```

**Expected:** Compose validation succeeds; dbt reports 4 models passed; the command reports 300 input/output rows
with all quality checks zero; only `silver-demo` is stopped afterward. The checked-in CI job repeats the Docker
flow and asserts the manifest/NDJSON row count.

## Prompt for agent

Read `compose.yaml`, `scripts/run_demo_elt.ps1`, `.github/workflows/ci.yml`, `README.md`,
`ARCHITECTURE.md`, and this ticket. Check active Docker services before running integration tests.

1. Keep `silver-demo` and `pipeline-demo` in their own internal network and profile.
2. Do not restart, stop, or reset the main app services or volumes.
3. Keep the one-shot resource limits and process-only credential generation.
4. Verify the 300-row manifest and DQ report; distinguish local results from hosted CI/CD.
5. Run the verification commands above and report exact container lifecycle and limits.

Constraints 1–6 all apply as specified in the table. No production deployment is allowed without an approved
target and data-governance decision.
