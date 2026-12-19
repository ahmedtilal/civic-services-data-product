import tempfile
from datetime import date
from pathlib import Path

import polars as pl

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.intermediate_store import IntermediateWindow, OverwriteResult
from civic_service_requests.sql_files import load_sql
from civic_service_requests.warehouse import INTERMEDIATE_DATASET, TableNotFoundError, Warehouse

LOAD_ACCEPTED = f"{INTERMEDIATE_DATASET}.load_accepted"
LOAD_REJECTS = f"{INTERMEDIATE_DATASET}.load_rejects"

_CREATE_STATEMENTS = ("create_service_requests", "create_rejects")


def _sql(name: str) -> str:
    return load_sql("bigquery/intermediate", name)


class BigQueryIntermediateStore:
    def __init__(self, warehouse: Warehouse) -> None:
        self.warehouse = warehouse

    def read_window(self, window_start: date, window_end: date) -> IntermediateWindow:
        bounds = {"window_start": window_start, "window_end": window_end}
        try:
            rows = self.warehouse.run(_sql("read_window"), bounds)
            counted = self.warehouse.run(_sql("count_rejects"), bounds)
        except TableNotFoundError:
            return IntermediateWindow(rows=pl.DataFrame(schema=CONTRACT_SCHEMA), rejected=0)
        return IntermediateWindow(
            rows=pl.DataFrame(rows, schema=CONTRACT_SCHEMA),
            rejected=counted[0]["rejected"] if counted else 0,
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
        for statement in _CREATE_STATEMENTS:
            self.warehouse.run(_sql(statement))
        with tempfile.TemporaryDirectory() as scratch:
            accepted_file = Path(scratch) / "accepted.parquet"
            rejects_file = Path(scratch) / "rejects.parquet"
            accepted.write_parquet(accepted_file)
            rejects.write_parquet(rejects_file)
            self.warehouse.load_parquet(LOAD_ACCEPTED, accepted_file)
            self.warehouse.load_parquet(LOAD_REJECTS, rejects_file)
        # DDL cannot run inside a BigQuery transaction, so the tables exist before this script.
        replaced = self.warehouse.run(
            _sql("overwrite_window"),
            {
                "window_start": window_start,
                "window_end": window_end,
                "build_run_id": build_run_id,
                "source_run_id": source_run_id,
            },
        )
        return OverwriteResult(
            deleted=replaced[0]["deleted"] if replaced else 0, inserted=accepted.height
        )
