import csv
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re

from api.roster import DEPARTMENTS


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "configs" / "demo_sources.json"


def load_sources():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    sources = {}
    for name, source in config["sources"].items():
        path = (CONFIG_PATH.parent / source["location"]).resolve()
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            sources[name] = (reader.fieldnames, list(reader))
    return config, sources


def test_source_config_and_mappings_match_fixture_schemas():
    config, sources = load_sources()
    assert config["version"] == 1
    assert set(config["sources"]) == {"hr_directory", "finance_payroll"}
    expected_mappings = {
        "hr_directory": {
            "matricule", "first_name", "last_name", "birth_date", "hire_date",
            "department", "team", "job_title", "is_manager", "etp",
        },
        "finance_payroll": {
            "matricule", "department", "team", "job_title", "annual_salary",
            "currency",
        },
    }
    for name, source in config["sources"].items():
        headers, rows = sources[name]
        assert source["kind"] == "csv"
        assert set(source["mapping"]) == expected_mappings[name]
        assert len(headers) == len(set(headers))
        assert set(headers) == set(source["mapping"].values())
        assert len(rows) == 300
        assert all(None not in row and all(row.values()) for row in rows)

    join = config["join"]
    assert join == {
        "left_source": "hr_directory",
        "left_column": config["sources"]["hr_directory"]["mapping"]["matricule"],
        "right_source": "finance_payroll",
        "right_column": config["sources"]["finance_payroll"]["mapping"]["matricule"],
    }
    assert set(sources["hr_directory"][0]).isdisjoint(sources["finance_payroll"][0])


def test_synthetic_people_and_payroll_reconcile():
    config, sources = load_sources()
    hr_mapping = config["sources"]["hr_directory"]["mapping"]
    finance_mapping = config["sources"]["finance_payroll"]["mapping"]

    def canonical_rows(name, mapping):
        return [
            {key: row[column] for key, column in mapping.items()}
            for row in sources[name][1]
        ]

    hr = canonical_rows("hr_directory", hr_mapping)
    finance = canonical_rows("finance_payroll", finance_mapping)
    expected_keys = {f"SYN-{number:04d}" for number in range(1, 301)}
    for rows in (hr, finance):
        keys = [row["matricule"] for row in rows]
        assert len(keys) == len(set(keys)) == 300
        assert set(keys) == expected_keys

    finance_by_key = {row["matricule"]: row for row in finance}
    teams = {
        department["name"]: {team["name"] for team in department["teams"]}
        for department in DEPARTMENTS
    }
    names = set()
    for person in hr:
        payroll = finance_by_key[person["matricule"]]
        assert all(person[field] == payroll[field] for field in ("department", "team", "job_title"))
        assert person["department"] in teams
        assert person["team"] in teams[person["department"]]
        assert not re.search(r"\b(?:synthetic|test|person)\b", person["job_title"], re.IGNORECASE)
        for field in ("first_name", "last_name"):
            assert re.fullmatch(r"[^\W\d_]+(?:[ '-][^\W\d_]+)*", person[field])
            assert person[field].casefold() not in {"person", "test", "synthetic"}
        names.add((person["first_name"], person["last_name"]))
        born, hired = date.fromisoformat(person["birth_date"]), date.fromisoformat(person["hire_date"])
        assert hired.year - born.year >= 18
        assert hired <= date(2026, 12, 31)
        assert person["is_manager"] in {"true", "false"}
        if person["is_manager"] == "false":
            assert not person["job_title"].lower().startswith(("responsable", "directeur", "directrice"))
        assert Decimal("0.1") <= Decimal(person["etp"]) <= Decimal("1.0")
        assert payroll["currency"] == "CHF"
        assert Decimal("50000") <= Decimal(payroll["annual_salary"]) <= Decimal("200000")

    assert len(names) == 300
    assert len({name[0] for name in names}) >= 20
    assert len({name[1] for name in names}) >= 20
