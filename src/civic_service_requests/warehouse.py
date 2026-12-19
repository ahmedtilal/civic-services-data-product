from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

# The SQL files qualify every table with a dataset named after a port (ADR 0004), because a
# dataset cannot be a parameter. Only the intermediate dataset is also needed in Python, for the
# scratch tables that the load jobs fill.
INTERMEDIATE_DATASET = "civic_services_intermediate"

type Param = str | int | float | date | datetime


class TableNotFoundError(Exception):
    pass


class Warehouse(Protocol):
    def run(self, sql: str, params: Mapping[str, Param] | None = None) -> list[dict[str, Any]]:
        """Run a statement or script with named `@params` and return the last result's rows."""
        ...

    def load_parquet(self, table: str, path: Path) -> None:
        """Replace `dataset.table` with the file's rows."""
        ...


class BigQueryWarehouse:
    def __init__(self, project: str, location: str) -> None:
        self.project = project
        self.client = bigquery.Client(project=project, location=location)

    def run(self, sql: str, params: Mapping[str, Param] | None = None) -> list[dict[str, Any]]:
        config = bigquery.QueryJobConfig(
            query_parameters=[_parameter(name, value) for name, value in (params or {}).items()]
        )
        try:
            result = self.client.query(sql, job_config=config).result()
        except NotFound as exc:
            raise TableNotFoundError(str(exc)) from exc
        return [dict(row) for row in result]

    def load_parquet(self, table: str, path: Path) -> None:
        config = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.PARQUET,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        with path.open("rb") as file:
            self.client.load_table_from_file(
                file, f"{self.project}.{table}", job_config=config
            ).result()


def _parameter(name: str, value: Param) -> bigquery.ScalarQueryParameter:
    # datetime is a date, so it is checked first.
    if isinstance(value, datetime):
        kind = "DATETIME"
    elif isinstance(value, date):
        kind = "DATE"
    elif isinstance(value, bool | int):
        kind = "INT64"
    elif isinstance(value, float):
        kind = "FLOAT64"
    else:
        kind = "STRING"
    return bigquery.ScalarQueryParameter(name, kind, value)
