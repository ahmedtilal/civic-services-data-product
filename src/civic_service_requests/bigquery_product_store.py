import json
import tempfile
from datetime import date
from pathlib import Path

import polars as pl

from civic_service_requests.product_store import ReplaceResult
from civic_service_requests.quality_report import QualityReport
from civic_service_requests.sql_files import load_sql
from civic_service_requests.warehouse import INTERMEDIATE_DATASET, TableNotFoundError, Warehouse

LOAD_PUBLISHED_ROWS = f"{INTERMEDIATE_DATASET}.load_published_rows"


def _sql(directory: str, name: str) -> str:
    return load_sql(f"bigquery/{directory}", name)


class BigQueryProductStore:
    def __init__(self, warehouse: Warehouse) -> None:
        self.warehouse = warehouse

    def published_statuses(self) -> list[str]:
        try:
            found = self.warehouse.run(_sql("odp", "published_statuses"))
        except TableNotFoundError:
            return []
        return [row["status"] for row in found]

    def replace_window(
        self, window_start: date, window_end: date, *, publish_run_id: str, rows: pl.DataFrame
    ) -> ReplaceResult:
        self.warehouse.run(_sql("odp", "create_snapshot"))
        with tempfile.TemporaryDirectory() as scratch:
            rows_file = Path(scratch) / "rows.parquet"
            rows.write_parquet(rows_file)
            self.warehouse.load_parquet(LOAD_PUBLISHED_ROWS, rows_file)
        replaced = self.warehouse.run(
            _sql("odp", "replace_window"),
            {
                "window_start": window_start,
                "window_end": window_end,
                "publish_run_id": publish_run_id,
            },
        )
        # Created only after a commit, so a first publish that fails leaves no view.
        self.warehouse.run(_sql("odp", "create_view"))
        return ReplaceResult(
            deleted=replaced[0]["deleted"] if replaced else 0, inserted=rows.height
        )

    def record_report(
        self,
        window_start: date,
        window_end: date,
        *,
        publish_run_id: str,
        outcome: str,
        report: QualityReport,
    ) -> None:
        self.warehouse.run(_sql("audit", "create_quality_reports"))
        self.warehouse.run(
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
