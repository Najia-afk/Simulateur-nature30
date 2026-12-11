from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from .config import ConfigError


_SOURCE_FIELDS = {
    "hr_directory": {
        "kind": "csv",
        "location": "../data_pipeline/demo_sources/hr_directory.csv",
        "mapping_fields": {
            "matricule", "first_name", "last_name", "birth_date", "hire_date",
            "department", "team", "job_title", "is_manager", "etp",
        },
    },
    "finance_payroll": {
        "kind": "csv",
        "location": "../data_pipeline/demo_sources/finance_payroll.csv",
        "mapping_fields": {
            "matricule", "department", "team", "job_title", "annual_salary", "currency",
        },
    },
}
_MODELS = {
    "stg_demo_hr", "stg_demo_finance", "demo_golden_roster", "demo_roster_quality",
}
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_DECIMAL = re.compile(r"^(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,2})?$")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _object(value: Any, keys: set[str], context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{context} must be an object")
    unknown, missing = set(value) - keys, keys - set(value)
    if unknown:
        raise ConfigError(f"{context} has unknown field(s): {', '.join(sorted(unknown))}")
    if missing:
        raise ConfigError(f"{context} is missing field(s): {', '.join(sorted(missing))}")
    return value


def load_demo_config(path: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    try:
        config = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ConfigError(f"cannot read demo JSON config: {error}") from error
    return validate_demo_config(config, path)


def validate_demo_config(
    config: Any, config_path: Path
) -> tuple[dict[str, Any], dict[str, Path]]:
    root = _object(
        config,
        {"version", "description", "sources", "join", "mdm_policy",
         "silver", "models", "quality_rules"},
        "demo config",
    )
    if type(root["version"]) is not int or root["version"] != 1:
        raise ConfigError("demo config version must be integer 1")
    if (not isinstance(root["description"], str)
            or "synthetic" not in root["description"].casefold()
            or len(root["description"]) > 300):
        raise ConfigError("demo description must identify synthetic data")

    sources = _object(root["sources"], set(_SOURCE_FIELDS), "sources")
    mappings = {}
    source_paths = {}
    config_root = config_path.resolve().parent.parent
    allowed_root = (config_root / "data_pipeline" / "demo_sources").resolve()
    for name, expected in _SOURCE_FIELDS.items():
        source = _object(sources[name], {"kind", "location", "mapping", "salary_basis"}
                         if name == "finance_payroll"
                         else {"kind", "location", "mapping"}, f"sources.{name}")
        if source["kind"] != expected["kind"] or source["location"] != expected["location"]:
            raise ConfigError(f"sources.{name} must use its checked-in synthetic fixture")
        mapping = _object(source["mapping"], expected["mapping_fields"], f"sources.{name}.mapping")
        columns = list(mapping.values())
        if (any(not isinstance(column, str) or not _IDENTIFIER.fullmatch(column) for column in columns)
                or len(columns) != len(set(columns))):
            raise ConfigError(f"sources.{name}.mapping has invalid or duplicate source columns")
        if name == "finance_payroll" and (
            source["salary_basis"] !=
            "Gross annual CHF salary at 100% activity, including 13 monthly payments."
        ):
            raise ConfigError("finance salary basis is not the reviewed CHF contract")
        source_path = (config_path.resolve().parent / source["location"]).resolve()
        if (not source_path.is_relative_to(allowed_root)
                or source_path.name != Path(expected["location"]).name
                or not source_path.is_file()):
            raise ConfigError(f"sources.{name} fixture path is outside the checked-in demo data")
        mappings[name] = mapping
        source_paths[name] = source_path

    join = _object(
        root["join"],
        {"left_source", "left_column", "right_source", "right_column"},
        "join",
    )
    if join != {
        "left_source": "hr_directory",
        "left_column": mappings["hr_directory"]["matricule"],
        "right_source": "finance_payroll",
        "right_column": mappings["finance_payroll"]["matricule"],
    }:
        raise ConfigError("join must match the configured synthetic employee key fields")

    mdm_policy = _object(
        root["mdm_policy"],
        {"match_key", "employee_master_source", "employee_master_model",
         "compensation_source", "compensation_model", "conflict_action"},
        "mdm_policy",
    )
    if mdm_policy != {
        "match_key": "matricule",
        "employee_master_source": "hr_directory",
        "employee_master_model": "stg_demo_hr",
        "compensation_source": "finance_payroll",
        "compensation_model": "stg_demo_finance",
        "conflict_action": "reject",
    }:
        raise ConfigError("mdm_policy must use the reviewed HR/payroll survivorship contract")

    silver = _object(root["silver"], {"kind", "dsn_env", "schema"}, "silver")
    if silver != {
        "kind": "adbc_postgres",
        "dsn_env": "NATURE30_SILVER_DSN",
        "schema": "nature30_silver",
    }:
        raise ConfigError("Silver must use the dedicated ADBC PostgreSQL connector contract")

    models = root["models"]
    if (not isinstance(models, list) or len(models) != len(_MODELS)
            or any(not isinstance(model, str) for model in models)
            or set(models) != _MODELS):
        raise ConfigError("models must select each checked-in demo model exactly once")

    rules = _object(
        root["quality_rules"],
        {"allowed_currency", "fte_min", "fte_max", "salary_min_chf",
         "salary_max_chf", "minimum_age_at_hire"},
        "quality_rules",
    )
    if rules["allowed_currency"] != "CHF":
        raise ConfigError("quality_rules.allowed_currency must be CHF")
    for name in ("fte_min", "fte_max", "salary_min_chf", "salary_max_chf"):
        if not isinstance(rules[name], str) or not _DECIMAL.fullmatch(rules[name]):
            raise ConfigError(f"quality_rules.{name} must be a bounded decimal string")
    if (not Decimal(rules["fte_min"]) > 0
            or Decimal(rules["fte_max"]) > 1
            or Decimal(rules["fte_min"]) > Decimal(rules["fte_max"])
            or Decimal(rules["salary_min_chf"]) <= 0
            or Decimal(rules["salary_max_chf"]) > 500000
            or Decimal(rules["salary_min_chf"]) > Decimal(rules["salary_max_chf"])):
        raise ConfigError("quality rule bounds are invalid")
    if (type(rules["minimum_age_at_hire"]) is not int
            or not 18 <= rules["minimum_age_at_hire"] <= 21):
        raise ConfigError("quality_rules.minimum_age_at_hire must be from 18 to 21")
    return root, source_paths
