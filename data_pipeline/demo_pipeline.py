from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from .cli import _write_profile
from .config import ConfigError
from .connectors import ADBCPostgresConnector
from .demo_config import load_demo_config


_DBT_PROJECT = Path(__file__).resolve().parent
_MEMORY_LIMIT = "512MB"
_THREADS = 1
_BATCH_SIZE = 1000
_GOLDEN_FIELDS = (
    "matricule", "first_name", "last_name", "department", "team",
    "birth_date", "hire_date", "job_title", "is_manager", "etp", "annual_salary",
)
_QUALITY_RULES = (
    "duplicate_hr_key", "duplicate_finance_key", "missing_payroll",
    "missing_hr_record", "source_reconciliation_mismatch",
    "invalid_hr_fields", "invalid_payroll_fields",
)


def _quality_counts(connection) -> dict[str, int]:
    """Measured failures per rule, including rules that produced no row and any unexpected rule id."""
    counts = {rule: 0 for rule in _QUALITY_RULES}
    for rule, count in connection.execute(
        "SELECT rule_id, COUNT(*) FROM demo_roster_quality GROUP BY rule_id ORDER BY rule_id"
    ).fetchall():
        counts[str(rule)] = int(count)
    return counts


def _stage_csv(path: Path, columns: list[str], target: Path) -> int:
    try:
        reader = pacsv.open_csv(
            path,
            read_options=pacsv.ReadOptions(block_size=1 << 20, use_threads=False),
        )
        if reader.schema.names != columns:
            raise ConfigError(f"CSV headers do not match the reviewed mapping: {path.name}")
        count = 0
        with pq.ParquetWriter(target, reader.schema, compression="zstd") as writer:
            for batch in reader:
                writer.write_batch(batch)
                count += batch.num_rows
    except (OSError, ValueError, pa.ArrowException) as error:
        raise ConfigError(f"cannot stage synthetic CSV source: {path.name}") from error
    if count == 0:
        raise ConfigError(f"synthetic CSV source is empty: {path.name}")
    return count


def _source_hash(config: dict[str, Any], paths: dict[str, Path]) -> str:
    digest = hashlib.sha256()
    digest.update(json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    for name in sorted(paths):
        digest.update(name.encode("utf-8"))
        with paths[name].open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
    return digest.hexdigest()


def _silver_parquet(
    connector: ADBCPostgresConnector,
    dsn: str,
    schema: str,
    source_name: str,
    columns: list[str],
    path: Path,
    expected_count: int,
) -> None:
    writer = None
    count = 0
    try:
        for batch in connector.read_batches(dsn, schema, source_name, columns):
            if writer is None:
                writer = pq.ParquetWriter(path, batch.schema, compression="zstd")
            writer.write_batch(batch)
            count += batch.num_rows
    except (OSError, ValueError, pa.ArrowException) as error:
        raise ConfigError(f"cannot export Silver source {source_name} to Arrow") from error
    finally:
        if writer is not None:
            writer.close()
    if count != expected_count:
        raise ConfigError(f"Silver row count changed for source {source_name}")


def _run_demo_dbt(
    config: dict[str, Any],
    work_dir: Path,
    hr_path: Path,
    finance_path: Path,
) -> Path:
    database_path = work_dir / "demo.duckdb"
    temp_dir = work_dir / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    profile_dir = work_dir / "profile"
    _write_profile(profile_dir, database_path, temp_dir)
    dbt = shutil.which("dbt")
    if dbt is None:
        candidate = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
        if candidate.is_file():
            dbt = str(candidate)
    if dbt is None:
        raise ConfigError("dbt executable is unavailable; install the pipeline requirements")
    environment = os.environ.copy()
    environment["ELT_LANDING_PATH"] = hr_path.resolve().as_posix()
    environment["DEMO_HR_LANDING_PATH"] = hr_path.resolve().as_posix()
    environment["DEMO_FINANCE_LANDING_PATH"] = finance_path.resolve().as_posix()
    variables = {
        "hr_mapping": config["sources"]["hr_directory"]["mapping"],
        "finance_mapping": config["sources"]["finance_payroll"]["mapping"],
        "mdm_policy": config["mdm_policy"],
        "quality_rules": config["quality_rules"],
        "rules": [{
            "id": "not_null",
            "parameters": {"columns": ["person_id"]},
        }],
    }
    args = [
        dbt, "build",
        "--project-dir", str(_DBT_PROJECT),
        "--profiles-dir", str(profile_dir),
        "--target-path", str(work_dir / "target"),
        "--log-path", str(work_dir / "logs"),
        "--select", *config["models"],
        "--vars", json.dumps(variables, separators=(",", ":")),
        "--no-use-colors",
    ]
    result = subprocess.run(args, cwd=_DBT_PROJECT, env=environment, check=False)
    if result.returncode:
        raise ConfigError(f"demo dbt build failed with exit code {result.returncode}")
    return database_path


def _json_value(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    return str(value)


def _write_golden(
    database_path: Path,
    output_dir: Path,
    config: dict[str, Any],
    source_counts: dict[str, int],
    source_hash: str,
) -> dict[str, Any]:
    connection = duckdb.connect(
        str(database_path),
        config={"memory_limit": _MEMORY_LIMIT, "threads": _THREADS},
    )
    try:
        quality_counts = _quality_counts(connection)
        failures = {rule: count for rule, count in quality_counts.items() if count}
        if failures:
            details = ", ".join(f"{rule}={count}" for rule, count in sorted(failures.items()))
            raise ConfigError(f"demo quality checks failed: {details}")
        row_count = connection.execute(
            "SELECT COUNT(*) FROM demo_golden_roster"
        ).fetchone()[0]
        if row_count == 0 or any(count != row_count for count in source_counts.values()):
            raise ConfigError("Golden output row count does not reconcile with both sources")

        run_id = str(uuid4())
        run_dir = output_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        rows_path = run_dir / "golden_roster.ndjson"
        manifest_path = run_dir / "manifest.json"
        completed = False
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", delete=False, dir=run_dir,
            ) as output:
                temp_rows = Path(output.name)
                cursor = connection.execute(
                    """
                    SELECT matricule, first_name, last_name, department, team,
                           birth_date, hire_date, job_title, is_manager, etp, annual_salary
                    FROM demo_golden_roster
                    ORDER BY matricule
                    """
                )
                while batch := cursor.fetchmany(_BATCH_SIZE):
                    for row in batch:
                        record = dict(zip(_GOLDEN_FIELDS, row))
                        record["etp"] = format(record["etp"], ".2f")
                        record["annual_salary"] = format(record["annual_salary"], ".2f")
                        output.write(json.dumps(
                            {key: _json_value(value) for key, value in record.items()},
                            ensure_ascii=False, separators=(",", ":"),
                        ) + "\n")
            os.replace(temp_rows, rows_path)
            # NamedTemporaryFile creates 0600 files owned by the pipeline UID; the Golden files are the
            # hand-over artefact for review and import, so make them readable by the host user.
            os.chmod(rows_path, 0o644)
            manifest = {
                "schema_version": 1,
                "run_id": run_id,
                "source_hash": source_hash,
                "row_count": row_count,
                "source_row_counts": source_counts,
                "models": config["models"],
                "quality_checks": quality_counts,
            }
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", delete=False, dir=run_dir,
            ) as output:
                temp_manifest = Path(output.name)
                json.dump(manifest, output, ensure_ascii=False, sort_keys=True, indent=2)
                output.write("\n")
            os.replace(temp_manifest, manifest_path)
            os.chmod(manifest_path, 0o644)
            completed = True
        finally:
            if not completed:
                shutil.rmtree(run_dir)
        return {
            "status": "ok",
            "run_id": run_id,
            "source_hash": source_hash,
            "input_rows": row_count,
            "output_rows": row_count,
            "output": str(run_dir),
            "duckdb_memory_limit": _MEMORY_LIMIT,
            "duckdb_threads": _THREADS,
        }
    finally:
        connection.close()


def run_demo(config_path: Path, output_dir: Path, work_root: Path) -> dict[str, Any]:
    config, source_paths = load_demo_config(config_path)
    dsn = os.environ.get(config["silver"]["dsn_env"])
    if not dsn:
        raise ConfigError(
            f"required Silver credential environment variable {config['silver']['dsn_env']} is unset"
        )
    source_hash = _source_hash(config, source_paths)
    output_dir = output_dir.resolve()
    work_root.mkdir(parents=True, exist_ok=True)
    connector = ADBCPostgresConnector()
    with TemporaryDirectory(prefix="nature30-demo-", dir=work_root) as scratch:
        work_dir = Path(scratch)
        source_counts = {}
        silver_inputs = {}
        for name, source in config["sources"].items():
            staged_path = work_dir / f"{name}.parquet"
            columns = list(source["mapping"].values())
            source_counts[name] = _stage_csv(source_paths[name], columns, staged_path)
            silver_inputs[name] = staged_path

        connector.ingest_parquet(
            dsn, config["silver"]["schema"], silver_inputs,
        )
        silver_paths = {}
        for name, source in config["sources"].items():
            target = work_dir / f"{name}-silver.parquet"
            _silver_parquet(
                connector,
                dsn,
                config["silver"]["schema"],
                name,
                list(source["mapping"].values()),
                target,
                source_counts[name],
            )
            silver_paths[name] = target

        database_path = _run_demo_dbt(
            config,
            work_dir,
            silver_paths["hr_directory"],
            silver_paths["finance_payroll"],
        )
        report = _write_golden(
            database_path, output_dir, config, source_counts, source_hash,
        )
    return report
