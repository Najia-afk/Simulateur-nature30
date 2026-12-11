from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import duckdb
import pyarrow.parquet as pq

from .config import ConfigError, load_config
from .ingress import canonical_schema, read_source


DBT_PROJECT = Path(__file__).resolve().parent
DUCKDB_MEMORY_LIMIT = "512MB"
DUCKDB_THREADS = 1
_WORK_MARKER = ".nature30-elt-workdir"
_GENERATED_PATHS = {
    "landing",
    "logs",
    "pipeline.duckdb",
    "pipeline.duckdb.wal",
    "profile",
    "target",
    "tmp",
    "canonical_roster.parquet",
}


def _validate_command(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    print(
        json.dumps(
            {
                "status": "valid",
                "version": config["version"],
                "source_kind": config["source"]["kind"],
                "models": config["models"],
                "rules": [rule["id"] for rule in config["rules"]],
            },
            sort_keys=True,
        )
    )
    return 0


def _write_profile(profile_dir: Path, database_path: Path, temp_dir: Path) -> None:
    profile_dir.mkdir(parents=True, exist_ok=True)
    text = f"""nature30_elt:
  target: local
  outputs:
    local:
      type: duckdb
      path: {json.dumps(database_path.as_posix())}
      threads: {DUCKDB_THREADS}
      settings:
        memory_limit: {json.dumps(DUCKDB_MEMORY_LIMIT)}
        threads: {DUCKDB_THREADS}
        temp_directory: {json.dumps(temp_dir.as_posix())}
"""
    (profile_dir / "profiles.yml").write_text(text, encoding="utf-8")


def _run_dbt(config: dict[str, Any], work_dir: Path, landing_path: Path) -> None:
    database_path = work_dir / "pipeline.duckdb"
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
    environment["ELT_LANDING_PATH"] = landing_path.resolve().as_posix()
    args = [
        dbt,
        "build",
        "--project-dir",
        str(DBT_PROJECT),
        "--profiles-dir",
        str(profile_dir),
        "--target-path",
        str(work_dir / "target"),
        "--log-path",
        str(work_dir / "logs"),
        "--select",
        *config["models"],
        "--vars",
        json.dumps({"rules": config["rules"]}, separators=(",", ":")),
        "--no-use-colors",
    ]
    result = subprocess.run(args, cwd=DBT_PROJECT, env=environment, check=False)
    if result.returncode:
        raise ConfigError(f"dbt build failed with exit code {result.returncode}")


def _acquire_lock(lock_dir: Path) -> Path:
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = lock_dir / ".nature30-elt.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise ConfigError("another pipeline job is already using this work directory") from error
    os.close(descriptor)
    return lock


def _prepare_work_dir(work_dir: Path, lock: Path) -> None:
    marker = work_dir / _WORK_MARKER
    entries = [path for path in work_dir.iterdir() if path not in {lock, marker}]
    if marker.exists():
        if marker.read_text(encoding="utf-8") != "nature30-elt-v1\n":
            raise ConfigError("work directory marker is invalid")
        unknown = [path.name for path in entries if path.name not in _GENERATED_PATHS]
        if unknown:
            raise ConfigError(
                "work directory contains unrecognized files: " + ", ".join(sorted(unknown))
            )
        for path in entries:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    elif entries:
        raise ConfigError("work directory must be empty before a run")
    marker.write_text("nature30-elt-v1\n", encoding="utf-8")


def _run_command(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    work_dir = args.work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    lock = _acquire_lock((args.lock_dir or work_dir).resolve())
    try:
        _prepare_work_dir(work_dir, lock)
        landing_dir = work_dir / "landing"
        landing_dir.mkdir()
        if config["source"]["kind"] == "parquet":
            configured_path = Path(config["source"]["location"])
            if not configured_path.is_absolute():
                configured_path = args.config.resolve().parent / configured_path
            source_path = args.input.resolve() if args.input else configured_path.resolve()
        else:
            source_path = args.input.resolve() if args.input else None
        landing_path = landing_dir / "people.parquet"
        input_rows = 0
        with pq.ParquetWriter(
            landing_path, canonical_schema(), compression="zstd"
        ) as writer:
            for batch in read_source(config["source"], source_path, config["mapping"]):
                writer.write_table(batch)
                input_rows += batch.num_rows

        _run_dbt(config, work_dir, landing_path)
        connection = duckdb.connect(
            str(work_dir / "pipeline.duckdb"),
            config={
                "memory_limit": DUCKDB_MEMORY_LIMIT,
                "threads": DUCKDB_THREADS,
                "temp_directory": str(work_dir / "tmp"),
            },
        )
        try:
            failures = connection.sql("SELECT count(*) FROM roster_quality").fetchall()[0][0]
            if failures:
                violations = connection.sql(
                    "SELECT violation FROM roster_quality ORDER BY violation LIMIT 20"
                ).fetchall()
                raise ConfigError(f"configured dbt checks failed: {violations}")
            output_rows = connection.execute(
                """
                SELECT count(*) FROM canonical_roster
                """
            ).fetchone()[0]
            if output_rows != input_rows:
                raise ConfigError("canonical output row count differs from source")
            output_path = work_dir / "canonical_roster.parquet"
            quoted_output_path = output_path.as_posix().replace("'", "''")
            connection.execute(
                f"""
                COPY (
                    SELECT person_id, department, job_title, fte, is_manager
                    FROM canonical_roster
                    ORDER BY person_id
                ) TO '{quoted_output_path}' (FORMAT PARQUET, COMPRESSION ZSTD)
                """
            )
        finally:
            connection.close()

        print(
            json.dumps(
                {
                    "status": "ok",
                    "input_rows": input_rows,
                    "output_rows": output_rows,
                    "columns": canonical_schema().names,
                    "output": str(output_path),
                    "duckdb_memory_limit": DUCKDB_MEMORY_LIMIT,
                    "duckdb_threads": DUCKDB_THREADS,
                },
                sort_keys=True,
            )
        )
        return 0
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def _demo_command(args: argparse.Namespace) -> int:
    from .demo_pipeline import run_demo

    report = run_demo(args.config, args.output_dir, args.work_root)
    print(json.dumps(report, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated Nature 30 Arrow/Parquet/dbt pipelines")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate the strict YAML config")
    validate.add_argument("--config", type=Path, required=True)
    validate.set_defaults(handler=_validate_command)
    run = subparsers.add_parser("run", help="run the configured read-only ingress and dbt models")
    run.add_argument("--config", type=Path, required=True)
    run.add_argument("--input", type=Path)
    run.add_argument("--work-dir", type=Path, default=Path(".test-data/elt"))
    run.add_argument("--lock-dir", type=Path)
    run.set_defaults(handler=_run_command)
    demo = subparsers.add_parser(
        "demo", help="run the synthetic HR/Finance Silver-to-Golden demonstration"
    )
    demo.add_argument("--config", type=Path, required=True)
    demo.add_argument("--output-dir", type=Path, default=Path(".test-data/demo"))
    demo.add_argument("--work-root", type=Path, default=Path(".test-data/demo-work"))
    demo.set_defaults(handler=_demo_command)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ConfigError as error:
        print(f"pipeline error: {error}", file=sys.stderr)
        return 2
    except Exception as error:
        print(f"pipeline execution failed: {type(error).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
