from __future__ import annotations

from pathlib import Path
import shutil
from types import SimpleNamespace
import uuid

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from data_pipeline.cli import _acquire_lock, main
from data_pipeline.config import ConfigError, load_config, validate_config
from data_pipeline.ingress import read_source


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "configs" / "demo.yml"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "people_300.parquet"


@pytest.fixture
def project_scratch():
    path = ROOT / ".test-data" / f"pipeline-tests-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_demo_config_is_strict_and_fixture_has_300_synthetic_records():
    config = load_config(CONFIG_PATH)
    fixture = pq.read_table(FIXTURE_PATH)

    assert config["source"] == {
        "kind": "parquet",
        "location": "../tests/fixtures/people_300.parquet",
    }
    assert fixture.num_rows == 300
    assert fixture.column_names == [
        "employee_code",
        "org_unit",
        "position_name",
        "capacity",
        "manager_flag",
    ]
    assert fixture.column("employee_code")[0].as_py() == "SYN-0001"
    assert fixture.column("employee_code")[-1].as_py() == "SYN-0300"


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda config: config.update({"unexpected": True}), "unknown field"),
        (
            lambda config: config["rules"].append(
                {"id": "sql", "parameters": {"statement": "DROP TABLE people"}}
            ),
            "not supported",
        ),
        (
            lambda config: config["models"].append("user_model"),
            "checked-in model",
        ),
        (
            lambda config: config["rules"][1]["parameters"].update(
                {"column": "department"}
            ),
            "unique column",
        ),
        (
            lambda config: config["source"].pop("location"),
            "missing field",
        ),
    ],
)
def test_config_rejects_unknown_fields_rules_models_and_parameters(mutate, message):
    config = load_config(CONFIG_PATH)
    mutate(config)

    with pytest.raises(ConfigError, match=message):
        validate_config(config)


def test_config_rejects_duplicate_yaml_keys(project_scratch):
    config_path = project_scratch / "duplicate.yml"
    config_path.write_text("version: 1\nversion: 1\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="duplicate YAML key"):
        load_config(config_path)


def test_shared_lock_rejects_a_second_job(project_scratch):
    lock = _acquire_lock(project_scratch / "locks")
    try:
        with pytest.raises(ConfigError, match="another pipeline job"):
            _acquire_lock(project_scratch / "locks")
    finally:
        lock.unlink()


def test_postgres_adapter_is_read_only_and_builds_only_validated_select(monkeypatch):
    import psycopg

    commands = []
    cursor_names = []
    batch_sizes = []

    class Cursor:
        description = [
            SimpleNamespace(name="employee_code"),
            SimpleNamespace(name="org_unit"),
            SimpleNamespace(name="position_name"),
            SimpleNamespace(name="capacity"),
            SimpleNamespace(name="manager_flag"),
        ]
        batches = [
            [("SYN-0001", "Finance", "Analyst", 0.8, False)],
            [("SYN-0002", "Finance", "Engineer", 1.0, True)],
            [],
        ]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __init__(self):
            self.batch_index = 0

        def execute(self, query):
            commands.append(query)

        def fetchmany(self, size):
            batch_sizes.append(size)
            batch = self.batches[self.batch_index]
            self.batch_index += 1
            return batch

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query):
            commands.append(query)

        def cursor(self, name):
            cursor_names.append(name)
            return Cursor()

    monkeypatch.setenv("NATURE30_SOURCE_DSN", "postgresql://synthetic.invalid/unused")
    monkeypatch.setattr(psycopg, "connect", lambda dsn: Connection())
    source = {
        "kind": "postgres",
        "location": "public.synthetic_people",
        "dsn_env": "NATURE30_SOURCE_DSN",
    }

    result = pa.concat_tables(
        list(
            read_source(
                source,
                None,
                {
                    "person_id": "employee_code",
                    "department": "org_unit",
                    "job_title": "position_name",
                    "fte": "capacity",
                    "is_manager": "manager_flag",
                },
            )
        )
    )

    assert commands == [
        "SET TRANSACTION READ ONLY",
        'SELECT "employee_code", "org_unit", "position_name", "capacity", "manager_flag" '
        'FROM "public"."synthetic_people"',
    ]
    assert result.num_rows == 2
    assert result.column_names == [
        "person_id",
        "department",
        "job_title",
        "fte",
        "is_manager",
    ]
    assert cursor_names == ["nature30_source"]
    assert batch_sizes == [1000, 1000, 1000]


def test_arrow_parquet_dbt_slice_is_deterministic_and_checked(project_scratch, capsys):
    outputs = []
    work_dir = project_scratch / "run"
    for use_explicit_input in (False, True):
        argv = [
            "run",
            "--config",
            str(CONFIG_PATH),
            "--work-dir",
            str(work_dir),
        ]
        if use_explicit_input:
            argv.extend(["--input", str(FIXTURE_PATH)])
        assert (
            main(argv) == 0
        )
        report = capsys.readouterr().out
        assert '"input_rows": 300' in report
        assert '"output_rows": 300' in report
        assert '"duckdb_memory_limit": "512MB"' in report
        assert '"duckdb_threads": 1' in report
        outputs.append(pq.read_table(work_dir / "canonical_roster.parquet"))

    assert outputs[0].equals(outputs[1])
    assert outputs[0].column_names == [
        "person_id",
        "department",
        "job_title",
        "fte",
        "is_manager",
    ]


def test_dbt_quality_model_rejects_duplicate_ids(project_scratch, capsys):
    table = pq.read_table(FIXTURE_PATH)
    duplicated = pa.concat_tables([table.slice(0, 299), table.slice(0, 1)])
    bad_fixture = project_scratch / "duplicate_people.parquet"
    pq.write_table(duplicated, bad_fixture)

    result = main(
        [
            "run",
            "--config",
            str(CONFIG_PATH),
            "--input",
            str(bad_fixture),
            "--work-dir",
            str(project_scratch / "bad-run"),
        ]
    )

    assert result == 2
    assert "configured dbt checks failed" in capsys.readouterr().err
