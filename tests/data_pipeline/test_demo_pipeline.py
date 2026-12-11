from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from data_pipeline.config import ConfigError, load_config, validate_config
from data_pipeline.connectors import ADBCPostgresConnector
from data_pipeline.demo_config import load_demo_config, validate_demo_config
from data_pipeline.demo_pipeline import _stage_csv
from data_pipeline.ingress import read_source


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "configs" / "demo_sources.json"


def test_demo_config_is_versioned_allowlisted_and_has_sql_rule_parameters():
    config, paths = load_demo_config(CONFIG_PATH)
    assert set(paths) == {"hr_directory", "finance_payroll"}
    assert config["silver"] == {
        "kind": "adbc_postgres",
        "dsn_env": "NATURE30_SILVER_DSN",
        "schema": "nature30_silver",
    }
    assert set(config["models"]) == {
        "stg_demo_hr", "stg_demo_finance", "demo_golden_roster", "demo_roster_quality",
    }
    assert config["mdm_policy"] == {
        "match_key": "matricule",
        "employee_master_source": "hr_directory",
        "employee_master_model": "stg_demo_hr",
        "compensation_source": "finance_payroll",
        "compensation_model": "stg_demo_finance",
        "conflict_action": "reject",
    }

    invalid = dict(config)
    invalid["quality_rules"] = dict(config["quality_rules"], salary_max_chf="999999.00")
    with pytest.raises(ConfigError, match="quality rule bounds"):
        validate_demo_config(invalid, CONFIG_PATH)

    invalid = dict(config)
    invalid["models"] = ["stg_demo_hr", "stg_demo_finance", "demo_golden_roster", {"sql": "DROP"}]
    with pytest.raises(ConfigError, match="checked-in demo model"):
        validate_demo_config(invalid, CONFIG_PATH)


def test_arrow_csv_staging_preserves_named_demo_records(tmp_path):
    config, paths = load_demo_config(CONFIG_PATH)
    columns = list(config["sources"]["hr_directory"]["mapping"].values())
    target = tmp_path / "hr.parquet"

    count = _stage_csv(paths["hr_directory"], columns, target)

    table = pq.read_table(target)
    assert count == table.num_rows == 300
    assert table.column("given_name")[0].as_py() == "Gabrielle"
    assert table.column("employee_key")[-1].as_py() == "SYN-0300"


def test_adbc_connector_uses_read_only_batched_queries_and_allowlisted_identifiers(monkeypatch):
    commands = []
    closed = []

    class Reader:
        def __iter__(self):
            return iter([pa.record_batch([["SYN-0001"]], names=["employee_key"])])

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query):
            commands.append(query)

        def fetch_record_batch(self):
            return Reader()

    class Connection:
        def cursor(self):
            return Cursor()

        def commit(self):
            commands.append("COMMIT")

        def close(self):
            closed.append(True)

    connector = ADBCPostgresConnector()
    monkeypatch.setattr(connector, "_connect", lambda _dsn: Connection())

    batches = list(connector.read_batches(
        "postgresql://unused", "nature30_silver", "hr_directory", ["employee_key"]
    ))

    assert batches[0].column(0)[0].as_py() == "SYN-0001"
    assert commands == [
        "SET TRANSACTION READ ONLY",
        'SELECT "employee_key" FROM "nature30_silver"."hr_directory"',
        "COMMIT",
    ]
    assert closed == [True]
    with pytest.raises(ConfigError, match="identifier"):
        list(connector.read_batches(
            "postgresql://unused", "nature30_silver", "hr_directory; DROP TABLE x",
            ["employee_key"],
        ))


@pytest.mark.parametrize(
    "kind,extra",
    [
        ("adbc_postgres", {}),
        ("odbc", {"plugin": "example.driver"}),
    ],
)
def test_configured_arrow_database_connectors_map_batches_to_canonical_rows(
    monkeypatch, kind, extra
):
    config = load_config(ROOT / "configs" / "demo.yml")
    config["source"] = {
        "kind": kind,
        "location": "public.synthetic_people",
        "dsn_env": "NATURE30_SOURCE_DSN",
        **extra,
    }
    validate_config(config)
    monkeypatch.setenv("NATURE30_SOURCE_DSN", "synthetic://unusable")
    batch = pa.record_batch(
        [
            ["SYN-0001"],
            ["Finance"],
            ["Analyst"],
            [0.8],
            [False],
        ],
        names=[
            "employee_code", "org_unit", "position_name", "capacity", "manager_flag",
        ],
    )

    class Plugin:
        def read_batches(self, dsn, schema, table, columns):
            assert dsn == "synthetic://unusable"
            assert (schema, table) == ("public", "synthetic_people")
            assert columns == [
                "employee_code", "org_unit", "position_name", "capacity", "manager_flag",
            ]
            yield batch

    if kind == "adbc_postgres":
        monkeypatch.setattr(
            ADBCPostgresConnector, "read_batches", Plugin.read_batches
        )
    else:
        import data_pipeline.ingress as ingress

        monkeypatch.setattr(ingress, "load_odbc_plugin", lambda _name: Plugin())

    rows = list(read_source(config["source"], None, config["mapping"]))
    assert rows[0].to_pylist() == [{
        "person_id": "SYN-0001",
        "department": "Finance",
        "job_title": "Analyst",
        "fte": 0.8,
        "is_manager": False,
    }]
