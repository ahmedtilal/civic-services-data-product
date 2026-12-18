import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import duckdb
import polars as pl

from civic_service_requests.contract import CONTRACT_COLUMNS

SNAPSHOT_TABLE = "products.service_requests_published"

_CREATE_STATEMENTS = (
    "CREATE SCHEMA IF NOT EXISTS products",
    f"""
    CREATE TABLE IF NOT EXISTS {SNAPSHOT_TABLE} (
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
        publish_run_id VARCHAR NOT NULL
    )
    """,
    # The explicit column list keeps processing columns out of the contract.
    f"""
    CREATE OR REPLACE VIEW products.civic_service_requests AS
    SELECT {CONTRACT_COLUMNS} FROM {SNAPSHOT_TABLE}
    """,
)


@dataclass(frozen=True)
class ReplaceResult:
    deleted: int
    inserted: int


class ProductStore(Protocol):
    def published_statuses(self) -> list[str]:
        """Distinct `status` values already published. A store never published to reads as empty."""
        ...

    def replace_window(
        self, window_start: date, window_end: date, *, publish_run_id: str, rows: pl.DataFrame
    ) -> ReplaceResult:
        """Replace the interval `[window_start, window_end)` of the output port in one transaction.

        Any failure leaves the previously published rows and the view intact.
        """
        ...


class DuckDbProductStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def published_statuses(self) -> list[str]:
        if not self.path.exists():
            return []
        with duckdb.connect(str(self.path), read_only=True) as con:
            try:
                found = con.execute(
                    f"SELECT DISTINCT status FROM {SNAPSHOT_TABLE} WHERE status IS NOT NULL"
                ).fetchall()
            except duckdb.CatalogException:
                return []
        return [status for (status,) in found]

    def replace_window(
        self, window_start: date, window_end: date, *, publish_run_id: str, rows: pl.DataFrame
    ) -> ReplaceResult:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with (
            tempfile.TemporaryDirectory() as scratch,
            duckdb.connect(str(self.path)) as con,
        ):
            rows_file = Path(scratch) / "rows.parquet"
            # DuckDB reads a Polars frame through pyarrow, which the project does not use.
            rows.write_parquet(rows_file)
            con.begin()
            try:
                # DDL is transactional in DuckDB, so a first publish that fails leaves no view.
                for statement in _CREATE_STATEMENTS:
                    con.execute(statement)
                row = con.execute(
                    f"SELECT count(*) FROM {SNAPSHOT_TABLE} "
                    "WHERE created_at >= ? AND created_at < ?",
                    [window_start, window_end],
                ).fetchone()
                deleted = row[0] if row else 0
                con.execute(
                    f"DELETE FROM {SNAPSHOT_TABLE} WHERE created_at >= ? AND created_at < ?",
                    [window_start, window_end],
                )
                # Upsert, so a request that moved here from another interval stays unique.
                con.execute(
                    f"""
                    INSERT INTO {SNAPSHOT_TABLE}
                    SELECT {CONTRACT_COLUMNS}, ? FROM read_parquet(?)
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
                        publish_run_id = excluded.publish_run_id
                    """,
                    [publish_run_id, str(rows_file)],
                )
            except BaseException:
                con.rollback()
                raise
            con.commit()
        return ReplaceResult(deleted=deleted, inserted=rows.height)
