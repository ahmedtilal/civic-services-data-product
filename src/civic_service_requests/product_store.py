import json
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import duckdb
import polars as pl

from civic_service_requests.quality_report import QualityReport
from civic_service_requests.sql_files import load_sql

PUBLISHED = "published"
FAILED = "failed"

_CREATE_ODP = ("create_schema", "create_snapshot", "create_view")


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

    def record_report(
        self,
        window_start: date,
        window_end: date,
        *,
        publish_run_id: str,
        outcome: str,
        report: QualityReport,
    ) -> None:
        """Keep the quality report of one publish attempt, whether it published or failed.

        Reports are only ever added, so they hold the history of every attempt.
        """
        ...


def _sql(directory: str, name: str) -> str:
    return load_sql(directory, name)


class DuckDbProductStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def published_statuses(self) -> list[str]:
        if not self.path.exists():
            return []
        with duckdb.connect(str(self.path), read_only=True) as con:
            try:
                found = con.execute(_sql("odp", "published_statuses")).fetchall()
            except duckdb.CatalogException:
                return []
        return [status for (status,) in found]

    def replace_window(
        self, window_start: date, window_end: date, *, publish_run_id: str, rows: pl.DataFrame
    ) -> ReplaceResult:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        bounds = {"window_start": window_start, "window_end": window_end}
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
                for statement in _CREATE_ODP:
                    con.execute(_sql("odp", statement))
                counted = con.execute(_sql("odp", "count_window"), bounds).fetchone()
                deleted = counted[0] if counted else 0
                con.execute(_sql("odp", "delete_window"), bounds)
                con.execute(
                    _sql("odp", "upsert_window"),
                    {"publish_run_id": publish_run_id, "rows_file": str(rows_file)},
                )
            except BaseException:
                con.rollback()
                raise
            con.commit()
        return ReplaceResult(deleted=deleted, inserted=rows.height)

    def record_report(
        self,
        window_start: date,
        window_end: date,
        *,
        publish_run_id: str,
        outcome: str,
        report: QualityReport,
    ) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(self.path)) as con:
            con.execute(_sql("audit", "create_schema"))
            con.execute(_sql("audit", "create_quality_reports"))
            con.execute(
                _sql("audit", "insert_quality_report"),
                {
                    "publish_run_id": publish_run_id,
                    "window_start": window_start,
                    "window_end": window_end,
                    "outcome": outcome,
                    "row_count": report.row_count,
                    "rejected": report.rejected,
                    "failures": json.dumps(report.failures),
                    "null_rates": json.dumps(report.null_rates),
                    "new_statuses": json.dumps(report.new_statuses),
                },
            )
