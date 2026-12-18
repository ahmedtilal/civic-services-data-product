import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import duckdb
import polars as pl

from civic_service_requests.contract import CONTRACT_COLUMNS, CONTRACT_SCHEMA

DEFAULT_DB_PATH = Path("data/civic.duckdb")

_CREATE_STATEMENTS = (
    "CREATE SCHEMA IF NOT EXISTS intermediate",
    """
    CREATE TABLE IF NOT EXISTS intermediate.service_requests (
        request_id VARCHAR PRIMARY KEY,
        created_at TIMESTAMP NOT NULL,
        closed_at TIMESTAMP,
        agency_code VARCHAR,
        problem_category VARCHAR,
        problem_detail VARCHAR,
        status VARCHAR,
        borough VARCHAR,
        latitude DOUBLE,
        longitude DOUBLE,
        source_run_id VARCHAR NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS intermediate.rejects (
        window_start DATE NOT NULL,
        window_end DATE NOT NULL,
        build_run_id VARCHAR NOT NULL,
        source_run_id VARCHAR NOT NULL,
        page_path VARCHAR NOT NULL,
        row_number BIGINT NOT NULL,
        unique_key VARCHAR,
        reason VARCHAR NOT NULL
    )
    """,
)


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


class DuckDbIntermediateStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read_window(self, window_start: date, window_end: date) -> IntermediateWindow:
        empty = IntermediateWindow(rows=pl.DataFrame(schema=CONTRACT_SCHEMA), rejected=0)
        if not self.path.exists():
            return empty
        with (
            tempfile.TemporaryDirectory() as scratch,
            duckdb.connect(str(self.path), read_only=True) as con,
        ):
            rows_file = Path(scratch) / "rows.parquet"
            try:
                con.execute(
                    f"COPY (SELECT {CONTRACT_COLUMNS} FROM intermediate.service_requests "
                    "WHERE created_at >= ? AND created_at < ? ORDER BY request_id) "
                    f"TO '{rows_file}' (FORMAT parquet)",
                    [window_start, window_end],
                )
                row = con.execute(
                    "SELECT count(*) FROM intermediate.rejects WHERE window_start = ? AND window_end = ?",
                    [window_start, window_end],
                ).fetchone()
            except duckdb.CatalogException:
                return empty
            return IntermediateWindow(
                rows=pl.read_parquet(rows_file), rejected=row[0] if row else 0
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
        with (
            tempfile.TemporaryDirectory() as scratch,
            duckdb.connect(str(self.path)) as con,
        ):
            accepted_file = Path(scratch) / "accepted.parquet"
            rejects_file = Path(scratch) / "rejects.parquet"
            # DuckDB reads a Polars frame through pyarrow, which the project does not use.
            accepted.write_parquet(accepted_file)
            rejects.write_parquet(rejects_file)
            for statement in _CREATE_STATEMENTS:
                con.execute(statement)
            con.begin()
            try:
                row = con.execute(
                    "SELECT count(*) FROM intermediate.service_requests "
                    "WHERE created_at >= ? AND created_at < ?",
                    [window_start, window_end],
                ).fetchone()
                deleted = row[0] if row else 0
                con.execute(
                    "DELETE FROM intermediate.service_requests WHERE created_at >= ? AND created_at < ?",
                    [window_start, window_end],
                )
                con.execute(
                    """
                    INSERT INTO intermediate.service_requests
                    SELECT request_id, created_at, closed_at, agency_code, problem_category,
                           problem_detail, status, borough, latitude, longitude, ?
                    FROM read_parquet(?)
                    ON CONFLICT (request_id) DO UPDATE SET
                        created_at = excluded.created_at,
                        closed_at = excluded.closed_at,
                        agency_code = excluded.agency_code,
                        problem_category = excluded.problem_category,
                        problem_detail = excluded.problem_detail,
                        status = excluded.status,
                        borough = excluded.borough,
                        latitude = excluded.latitude,
                        longitude = excluded.longitude,
                        source_run_id = excluded.source_run_id
                    """,
                    [source_run_id, str(accepted_file)],
                )
                con.execute(
                    "DELETE FROM intermediate.rejects WHERE window_start = ? AND window_end = ?",
                    [window_start, window_end],
                )
                con.execute(
                    """
                    INSERT INTO intermediate.rejects
                    SELECT ?, ?, ?, ?, page_path, row_number, unique_key, reason
                    FROM read_parquet(?)
                    """,
                    [window_start, window_end, build_run_id, source_run_id, str(rejects_file)],
                )
            except BaseException:
                con.rollback()
                raise
            con.commit()
        return OverwriteResult(deleted=deleted, inserted=accepted.height)
