from datetime import date, datetime

import polars as pl

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.intermediate_store import DuckDbIntermediateStore
from civic_service_requests.pipelines.build_intermediate.transform import REJECTS_SCHEMA
from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import make_read_intermediate_window
from civic_service_requests.product_store import DuckDbProductStore


def frame(status: str) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                **dict.fromkeys(CONTRACT_SCHEMA),
                "request_id": "1",
                "created_at": datetime(2025, 1, 2),
                "status": status,
            }
        ],
        schema=CONTRACT_SCHEMA,
    )


def test_the_batch_holds_the_staged_interval_and_the_statuses_already_published(tmp_path):
    database = tmp_path / "civic.duckdb"
    intermediate, products = DuckDbIntermediateStore(database), DuckDbProductStore(database)
    intermediate.overwrite_window(
        date(2025, 1, 1),
        date(2025, 1, 8),
        build_run_id="build-1",
        source_run_id="raw-1",
        accepted=frame("Escalated"),
        rejects=pl.DataFrame(schema=REJECTS_SCHEMA),
    )
    products.replace_window(
        date(2024, 12, 1),
        date(2024, 12, 8),
        publish_run_id="p-0",
        rows=frame("Open").with_columns(
            request_id=pl.lit("0"), created_at=pl.lit(datetime(2024, 12, 2))
        ),
    )

    batch = make_read_intermediate_window(intermediate, products)(PublishProductContext())

    assert batch.rows["status"].to_list() == ["Escalated"]
    assert batch.known_statuses == {"Open"}
