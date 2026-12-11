from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import yaml


CANONICAL_TYPES = {
    "person_id": "string",
    "department": "string",
    "job_title": "string",
    "fte": "number",
    "is_manager": "boolean",
}
MODEL_ALLOWLIST = {"stg_people", "canonical_roster", "roster_quality"}
REQUIRED_MODELS = {"stg_people", "canonical_roster", "roster_quality"}
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
_PLUGIN_NAME = re.compile(r"^[a-z][a-z0-9._-]{0,62}$")


class ConfigError(ValueError):
    pass


class _UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str):
            raise ConfigError("YAML mapping keys must be strings")
        if key in mapping:
            raise ConfigError(f"duplicate YAML key: {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def _object(value: Any, keys: set[str], context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{context} must be a mapping")
    if any(not isinstance(key, str) for key in value):
        raise ConfigError(f"{context} field names must be strings")
    unknown = set(value) - keys
    missing = keys - set(value)
    if unknown:
        raise ConfigError(f"{context} has unknown field(s): {', '.join(sorted(unknown))}")
    if missing:
        raise ConfigError(f"{context} is missing field(s): {', '.join(sorted(missing))}")
    return value


def _identifier(value: Any, context: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ConfigError(f"{context} must be a simple SQL identifier")
    return value


def load_config(path: Path) -> dict[str, Any]:
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except (OSError, yaml.YAMLError) as error:
        raise ConfigError(f"cannot read YAML config: {error}") from error
    return validate_config(data)


def validate_config(data: Any) -> dict[str, Any]:
    root = _object(data, {"version", "source", "mapping", "rules", "models"}, "config")
    if type(root["version"]) is not int or root["version"] != 1:
        raise ConfigError("version must be integer 1")

    source = root["source"]
    if (
        not isinstance(source, dict)
        or not isinstance(source.get("kind"), str)
        or source["kind"] not in {"parquet", "postgres", "adbc_postgres", "odbc"}
    ):
        raise ConfigError("source.kind must be parquet, postgres, adbc_postgres or odbc")
    if source["kind"] == "parquet":
        _object(source, {"kind", "location"}, "source")
        if (
            not isinstance(source["location"], str)
            or not source["location"].strip()
            or "://" in source["location"]
        ):
            raise ConfigError("source.location must be a Parquet path")
    else:
        expected = {"kind", "location", "dsn_env", "plugin"} if source["kind"] == "odbc" else {
            "kind", "location", "dsn_env"
        }
        _object(source, expected, "source")
        location = source["location"]
        if not isinstance(location, str) or location.count(".") != 1:
            raise ConfigError("source.location must be a schema-qualified table name")
        schema, relation = location.split(".")
        _identifier(schema, "source.table schema")
        _identifier(relation, "source.table name")
        if not isinstance(source["dsn_env"], str) or not _ENV_NAME.fullmatch(source["dsn_env"]):
            raise ConfigError("source.dsn_env must be an environment variable name")
        if source["kind"] == "odbc" and (
            not isinstance(source["plugin"], str) or not _PLUGIN_NAME.fullmatch(source["plugin"])
        ):
            raise ConfigError("source.plugin must name an installed connector")

    mapping = root["mapping"]
    if not isinstance(mapping, dict) or set(mapping) != set(CANONICAL_TYPES):
        raise ConfigError(
            "mapping must define exactly: " + ", ".join(sorted(CANONICAL_TYPES))
        )
    source_columns = []
    for canonical, source_column in mapping.items():
        _identifier(source_column, f"mapping.{canonical}")
        source_columns.append(source_column)
    if len(set(source_columns)) != len(source_columns):
        raise ConfigError("mapping source column names must be unique")

    rules = root["rules"]
    if not isinstance(rules, list) or not rules:
        raise ConfigError("rules must be a non-empty list")
    for index, rule in enumerate(rules):
        if (
            not isinstance(rule, dict)
            or not isinstance(rule.get("id"), str)
            or rule["id"] not in {"not_null", "unique", "range"}
        ):
            raise ConfigError(f"rules[{index}].id is not supported")
        rule_id = rule["id"]
        if rule_id == "not_null":
            _object(rule, {"id", "parameters"}, f"rules[{index}]")
            parameters = _object(
                rule["parameters"], {"columns"}, f"rules[{index}].parameters"
            )
            columns = parameters["columns"]
            if (
                not isinstance(columns, list)
                or not columns
                or any(not isinstance(column, str) or column not in CANONICAL_TYPES for column in columns)
                or len(set(columns)) != len(columns)
            ):
                raise ConfigError(
                    f"rules[{index}].parameters.columns must be unique canonical fields"
                )
        elif rule_id == "unique":
            _object(rule, {"id", "parameters"}, f"rules[{index}]")
            parameters = _object(
                rule["parameters"], {"column"}, f"rules[{index}].parameters"
            )
            if not isinstance(parameters["column"], str) or parameters["column"] != "person_id":
                raise ConfigError(f"rules[{index}] unique column is not supported")
        else:
            _object(rule, {"id", "parameters"}, f"rules[{index}]")
            parameters = _object(
                rule["parameters"], {"column", "min", "max"}, f"rules[{index}].parameters"
            )
            minimum, maximum = parameters["min"], parameters["max"]
            if parameters["column"] != "fte":
                raise ConfigError(f"rules[{index}] range column must be 'fte'")
            if (
                isinstance(minimum, bool)
                or not isinstance(minimum, (int, float))
                or not math.isfinite(minimum)
                or isinstance(maximum, bool)
                or not isinstance(maximum, (int, float))
                or not math.isfinite(maximum)
                or minimum > maximum
            ):
                raise ConfigError(f"rules[{index}] range bounds must be finite and ordered")

    models = root["models"]
    if (
        not isinstance(models, list)
        or not models
        or any(not isinstance(model, str) for model in models)
        or any(model not in MODEL_ALLOWLIST for model in models)
        or len(set(models)) != len(models)
        or not REQUIRED_MODELS.issubset(models)
    ):
        raise ConfigError(
            "models must select each checked-in model exactly once from: "
            + ", ".join(sorted(MODEL_ALLOWLIST))
        )
    return root
