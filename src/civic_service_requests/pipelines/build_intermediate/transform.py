from dataclasses import dataclass

import polars as pl

from civic_service_requests.pipelines.build_intermediate.context import BuildIntermediateContext
from civic_service_requests.pipelines.build_intermediate.read import RawPage, RawRun

MISSING_KEY = "missing_unique_key"
UNPARSEABLE_CREATED = "unparseable_created_date"

TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S%.f"

# Contract field -> source column (product.yaml output_port.schema_fields).
SOURCE_COLUMNS = {
    "request_id": "unique_key",
    "created_at": "created_date",
    "closed_at": "closed_date",
    "agency_code": "agency",
    "problem_category": "complaint_type",
    "problem_detail": "descriptor",
    "status": "status",
    "borough": "borough",
    "latitude": "latitude",
    "longitude": "longitude",
}

ACCEPTED_SCHEMA = {
    "request_id": pl.String,
    "created_at": pl.Datetime,
    "closed_at": pl.Datetime,
    "agency_code": pl.String,
    "problem_category": pl.String,
    "problem_detail": pl.String,
    "status": pl.String,
    "borough": pl.String,
    "latitude": pl.Float64,
    "longitude": pl.Float64,
}
REJECTS_SCHEMA = {
    "page_path": pl.String,
    "row_number": pl.Int64,
    "unique_key": pl.String,
    "reason": pl.String,
}


@dataclass(frozen=True)
class Normalized:
    accepted: pl.DataFrame
    rejects: pl.DataFrame
    duplicates_dropped: int


def _blank_to_null(column: str) -> pl.Expr:
    text = pl.col(column).str.strip_chars()
    return pl.when(text == "").then(None).otherwise(text).alias(column)


def _contract_view(frame: pl.DataFrame) -> pl.DataFrame:
    """Source columns as trimmed strings, with blanks and absent columns as null."""
    present = {name: _blank_to_null(name) for name in frame.columns}
    return frame.select(
        *(
            present[source] if source in present else pl.lit(None, pl.String).alias(source)
            for source in SOURCE_COLUMNS.values()
        )
    )


def _normalize_page(page: RawPage) -> tuple[pl.DataFrame, pl.DataFrame]:
    view = _contract_view(page.frame).with_row_index("row_number", offset=1)
    created = pl.col("created_date").str.to_datetime(TIMESTAMP_FORMAT, strict=False)
    view = view.with_columns(
        pl.when(pl.col("unique_key").is_null())
        .then(pl.lit(MISSING_KEY))
        .when(created.is_null())
        .then(pl.lit(UNPARSEABLE_CREATED))
        .alias("reason")
    )
    rejects = view.filter(pl.col("reason").is_not_null()).select(
        pl.lit(page.path).alias("page_path"),
        pl.col("row_number").cast(pl.Int64),
        "unique_key",
        "reason",
    )
    accepted = view.filter(pl.col("reason").is_null()).select(
        pl.col("unique_key").alias("request_id"),
        created.alias("created_at"),
        pl.col("closed_date").str.to_datetime(TIMESTAMP_FORMAT, strict=False).alias("closed_at"),
        pl.col("agency").alias("agency_code"),
        pl.col("complaint_type").alias("problem_category"),
        pl.col("descriptor").alias("problem_detail"),
        "status",
        "borough",
        pl.col("latitude").cast(pl.Float64, strict=False),
        pl.col("longitude").cast(pl.Float64, strict=False),
    )
    return accepted, rejects


def normalize_run(context: BuildIntermediateContext, run: RawRun) -> Normalized:
    return normalize(run.pages)


def normalize(pages: list[RawPage]) -> Normalized:
    parts = [_normalize_page(page) for page in pages]
    accepted = pl.concat([a for a, _ in parts] + [pl.DataFrame(schema=ACCEPTED_SCHEMA)])
    rejects = pl.concat([r for _, r in parts] + [pl.DataFrame(schema=REJECTS_SCHEMA)])
    unique = accepted.unique(subset="request_id", keep="last", maintain_order=True)
    return Normalized(
        accepted=unique,
        rejects=rejects,
        duplicates_dropped=accepted.height - unique.height,
    )
