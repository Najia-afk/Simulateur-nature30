from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterator

import pyarrow as pa
import pyarrow.compute as pc

from .config import CANONICAL_TYPES, ConfigError
from .connectors import ADBCPostgresConnector, ParquetConnector, load_odbc_plugin


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_BATCH_SIZE = 1000
_ARROW_TYPES = {
    "string": pa.string(),
    "number": pa.float64(),
    "boolean": pa.bool_(),
}


def canonical_schema() -> pa.Schema:
    return pa.schema(
        [(name, _ARROW_TYPES[kind]) for name, kind in CANONICAL_TYPES.items()]
    )


def _quote_identifier(identifier: str) -> str:
    if not _IDENTIFIER.fullmatch(identifier):
        raise ConfigError("source identifier is not valid")
    return '"' + identifier.replace('"', '""') + '"'


def _read_postgres(
    source: dict[str, Any], source_columns: list[str]
) -> Iterator[pa.Table]:
    try:
        import psycopg
    except ImportError as error:
        raise ConfigError("PostgreSQL adapter requires the pipeline psycopg dependency") from error

    dsn = os.environ.get(source["dsn_env"])
    if not dsn:
        raise ConfigError(f"required source credential environment variable {source['dsn_env']} is unset")
    schema, relation = source["location"].split(".")
    columns = ", ".join(_quote_identifier(name) for name in source_columns)
    table_name = f"{_quote_identifier(schema)}.{_quote_identifier(relation)}"
    try:
        with psycopg.connect(dsn) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            with connection.cursor(name="nature30_source") as cursor:
                cursor.execute(f"SELECT {columns} FROM {table_name}")
                names = [column.name for column in cursor.description]
                while rows := cursor.fetchmany(_BATCH_SIZE):
                    yield pa.Table.from_pylist(
                        [dict(zip(names, row)) for row in rows]
                    )
    except Exception as error:
        raise ConfigError("read-only PostgreSQL source query failed") from error


def read_source(
    source: dict[str, Any], source_path: Path | None, mapping: dict[str, str]
) -> Iterator[pa.Table]:
    source_columns = list(mapping.values())
    if source["kind"] == "parquet":
        if source_path is None:
            raise ConfigError("Parquet source requires --input")
        source_batches = (
            pa.Table.from_batches([batch])
            for batch in ParquetConnector().read_batches(source_path, source_columns)
        )
    else:
        if source_path is not None:
            raise ConfigError("--input can only be used with a Parquet source")
        if source["kind"] == "postgres":
            source_batches = _read_postgres(source, source_columns)
        else:
            dsn = os.environ.get(source["dsn_env"])
            if not dsn:
                raise ConfigError(
                    f"required source credential environment variable {source['dsn_env']} is unset"
                )
            schema, relation = source["location"].split(".")
            connector = (
                ADBCPostgresConnector()
                if source["kind"] == "adbc_postgres"
                else load_odbc_plugin(source["plugin"])
            )
            source_batches = (
                pa.Table.from_batches([batch])
                for batch in connector.read_batches(dsn, schema, relation, source_columns)
            )

    by_source_name = {source_name: canonical for canonical, source_name in mapping.items()}
    for table in source_batches:
        table = table.rename_columns([by_source_name[name] for name in table.column_names])
        canonical_columns = []
        for name, kind in CANONICAL_TYPES.items():
            try:
                canonical_columns.append(
                    pc.cast(table[name], _ARROW_TYPES[kind], safe=True)
                )
            except (pa.ArrowException, TypeError) as error:
                raise ConfigError(
                    f"source field for {name} has an incompatible type"
                ) from error
        yield pa.Table.from_arrays(canonical_columns, schema=canonical_schema())
