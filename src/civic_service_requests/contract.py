import polars as pl

# The ten product fields (product.yaml output_port.schema_fields), as Polars types.
CONTRACT_SCHEMA = {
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
CONTRACT_COLUMNS = ", ".join(CONTRACT_SCHEMA)
