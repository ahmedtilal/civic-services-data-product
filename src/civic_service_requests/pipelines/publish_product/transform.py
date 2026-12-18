from dataclasses import dataclass

import polars as pl

from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import IntermediateBatch

INTERVAL_HAS_NO_ROWS = "interval_has_no_rows"
MISSING_REQUIRED_FIELD = "missing_request_id_or_created_at"
DUPLICATE_REQUEST_ID = "duplicate_request_id"
COORDINATES_OUT_OF_RANGE = "coordinates_out_of_range"

REPORTED_NULL_FIELDS = ("closed_at", "latitude", "longitude")


@dataclass(frozen=True)
class QualityReport:
    """Counts only. A failure names a rule and how many rows broke it, never a row."""

    row_count: int
    failures: dict[str, int]
    null_rates: dict[str, float]
    new_statuses: list[str]
    rejected: int

    @property
    def passed(self) -> bool:
        return not self.failures


def _failures(rows: pl.DataFrame) -> dict[str, int]:
    if rows.is_empty():
        return {INTERVAL_HAS_NO_ROWS: 1}
    counts = {
        MISSING_REQUIRED_FIELD: rows.filter(
            pl.col("request_id").is_null() | pl.col("created_at").is_null()
        ).height,
        DUPLICATE_REQUEST_ID: rows["request_id"].drop_nulls().len()
        - rows["request_id"].drop_nulls().n_unique(),
        COORDINATES_OUT_OF_RANGE: rows.filter(
            ~pl.col("latitude").fill_null(0).is_between(-90, 90)
            | ~pl.col("longitude").fill_null(0).is_between(-180, 180)
        ).height,
    }
    return {rule: count for rule, count in counts.items() if count}


def check_quality(context: PublishProductContext, staged: IntermediateBatch) -> QualityReport:
    rows = staged.rows
    null_rates = {
        name: rows[name].null_count() / rows.height if rows.height else 0.0
        for name in REPORTED_NULL_FIELDS
    }
    statuses = set(rows["status"].drop_nulls().to_list())
    return QualityReport(
        row_count=rows.height,
        failures=_failures(rows),
        null_rates=null_rates,
        new_statuses=sorted(statuses - staged.known_statuses),
        rejected=staged.rejected,
    )
