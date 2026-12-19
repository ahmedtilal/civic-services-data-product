import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import duckdb
import polars as pl

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.sql_files import load_sql

DEFAULT_DB_PATH = Path("data/civic.duckdb")

_CREATE_STATEMENTS = ("create_schema", "create_service_requests", "create_rejects")


@dataclass(frozen=True)
class OverwriteResult:
    deleted: int
    inserted: int


@dataclass(frozen=True)
class IntermediateWindow:
    rows: pl.DataFrame
    rejected: int


class IntermediateStore(Protocol):
    def read_window(self, window_start: date, window_end: date) -> IntermediateWindow:
        """The product fields of rows with `created_at` in `[window_start, window_end)`.

        `rejected` counts the rejects recorded for exactly that window. A store that was
        never built reads as empty.
        """
        ...

    def overwrite_window(
        self,
        window_start: date,
        window_end: date,
        *,
        build_run_id: str,
        source_run_id: str,
        accepted: pl.DataFrame,
        rejects: pl.DataFrame,
    ) -> OverwriteResult:
        """Replace the interval `[window_start, window_end)` in one transaction.

        Rows whose `created_at` is in the interval and the interval's rejects are removed,
        then `accepted` and `rejects` are stored. Any failure leaves the old interval intact.
        """
        ...


def _sql(name: str) -> str:
    return load_sql("intermediate", name)


class DuckDbIntermediateStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read_window(self, window_start: date, window_end: date) -> IntermediateWindow:
        empty = IntermediateWindow(rows=pl.DataFrame(schema=CONTRACT_SCHEMA), rejected=0)
        if not self.path.exists():
            return empty
        bounds = {"window_start": window_start, "window_end": window_end}
        with duckdb.connect(str(self.path), read_only=True) as con:
            try:
                rows = con.execute(_sql("read_window"), bounds).fetchall()
                counted = con.execute(_sql("count_rejects"), bounds).fetchone()
            except duckdb.CatalogException:
                return empty
        return IntermediateWindow(
            rows=pl.DataFrame(rows, schema=CONTRACT_SCHEMA, orient="row"),
            rejected=counted[0] if counted else 0,
        )

    def overwrite_window(
        self,
        window_start: date,
        window_end: date,
        *,
        build_run_id: str,
        source_run_id: str,
        accepted: pl.DataFrame,
        rejects: pl.DataFrame,
    ) -> OverwriteResult:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        bounds = {"window_start": window_start, "window_end": window_end}
        with (
            tempfile.TemporaryDirectory() as scratch,
            duckdb.connect(str(self.path)) as con,
        ):
            accepted_file = Path(scratch) / "accepted.parquet"
            rejects_file = Path(scratch) / "rejects.parquet"
            # DuckDB reads a Polars frame through pyarrow, which the project does not use.
            accepted.write_parquet(accepted_file)
            rejects.write_parquet(rejects_file)
            con.begin()
            try:
                for statement in _CREATE_STATEMENTS:
                    con.execute(_sql(statement))
                counted = con.execute(_sql("count_window"), bounds).fetchone()
                deleted = counted[0] if counted else 0
                con.execute(_sql("delete_window"), bounds)
                con.execute(
                    _sql("upsert_requests"),
                    {"source_run_id": source_run_id, "accepted_file": str(accepted_file)},
                )
                con.execute(_sql("delete_rejects"), bounds)
                con.execute(
                    _sql("insert_rejects"),
                    {
                        **bounds,
                        "build_run_id": build_run_id,
                        "source_run_id": source_run_id,
                        "rejects_file": str(rejects_file),
                    },
                )
            except BaseException:
                con.rollback()
                raise
            con.commit()
        return OverwriteResult(deleted=deleted, inserted=accepted.height)
