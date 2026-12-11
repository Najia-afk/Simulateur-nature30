from __future__ import annotations

from importlib.metadata import entry_points
from pathlib import Path
import re
from typing import Iterator, Protocol, Sequence, runtime_checkable

import pyarrow as pa
import pyarrow.parquet as pq

from .config import ConfigError


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_BATCH_SIZE = 1000


@runtime_checkable
class ODBCSourcePlugin(Protocol):
    def read_batches(
        self, dsn: str, schema: str, table: str, columns: Sequence[str]
    ) -> Iterator[pa.RecordBatch]:
        """Return Arrow batches from a read-only, allowlisted source relation."""


def load_odbc_plugin(name: str) -> ODBCSourcePlugin:
    available = entry_points(group="nature30.data_pipeline.connectors")
    matching = [plugin for plugin in available if plugin.name == name]
    if len(matching) != 1:
        raise ConfigError(f"ODBC connector plugin {name!r} is not installed exactly once")
    plugin = matching[0].load()()
    if not isinstance(plugin, ODBCSourcePlugin):
        raise ConfigError(f"ODBC connector plugin {name!r} does not implement the Arrow contract")
    return plugin


class ParquetConnector:
    def read_batches(self, path: Path, columns: Sequence[str]) -> Iterator[pa.RecordBatch]:
        if not path.is_file():
            raise ConfigError("Parquet source does not exist")
        try:
            parquet = pq.ParquetFile(path)
            if any(column not in parquet.schema_arrow.names for column in columns):
                raise ConfigError("Parquet source is missing a configured column")
            yield from parquet.iter_batches(batch_size=_BATCH_SIZE, columns=list(columns))
        except (OSError, ValueError, pa.ArrowException) as error:
            raise ConfigError("cannot read Parquet source") from error


class ADBCPostgresConnector:
    def _connect(self, dsn: str):
        try:
            import adbc_driver_postgresql.dbapi as dbapi
        except ImportError as error:
            raise ConfigError("ADBC PostgreSQL adapter is unavailable") from error
        return dbapi.connect(dsn)

    def ingest_parquet(
        self, dsn: str, schema: str, tables: dict[str, Path]
    ) -> None:
        if not _IDENTIFIER.fullmatch(schema) or any(
            not _IDENTIFIER.fullmatch(table) for table in tables
        ):
            raise ConfigError("Silver table identifier is invalid")
        connection = self._connect(dsn)
        try:
            with connection.cursor() as cursor:
                cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
                for table, path in tables.items():
                    if not path.is_file():
                        raise ConfigError("Silver input file does not exist")
                    parquet = pq.ParquetFile(path)
                    batches = parquet.iter_batches(batch_size=_BATCH_SIZE)
                    reader = pa.RecordBatchReader.from_batches(parquet.schema_arrow, batches)
                    cursor.adbc_ingest(table, reader, mode="replace", db_schema_name=schema)
            connection.commit()
        finally:
            connection.close()

    def read_batches(
        self, dsn: str, schema: str, table: str, columns: Sequence[str]
    ) -> Iterator[pa.RecordBatch]:
        identifiers = [schema, table, *columns]
        if any(not _IDENTIFIER.fullmatch(identifier) for identifier in identifiers):
            raise ConfigError("PostgreSQL source identifier is invalid")
        selected = ", ".join(f'"{column}"' for column in columns)
        query = f'SELECT {selected} FROM "{schema}"."{table}"'
        connection = self._connect(dsn)
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute(query)
                reader = cursor.fetch_record_batch()
                yield from reader
            connection.commit()
        finally:
            connection.close()
