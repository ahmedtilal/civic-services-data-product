from datetime import date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest
from masoora import StepExecutionError
from masoora.testing import make_pipeline_fixture

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.intermediate_store import DuckDbIntermediateStore
from civic_service_requests.pipelines.build_intermediate.transform import REJECTS_SCHEMA
from civic_service_requests.pipelines.publish_product import (
    PublishProductContext,
    build_pipeline,
    run,
)
from civic_service_requests.pipelines.publish_product.pipeline import (
    INTERMEDIATE_BATCH,
    QUALITY_REPORT,
)
from civic_service_requests.pipelines.publish_product.read import IntermediateBatch
from civic_service_requests.pipelines.publish_product.transform import (
    COORDINATES_OUT_OF_RANGE,
    INTERVAL_HAS_NO_ROWS,
)
from civic_service_requests.pipelines.publish_product.write import QualityCheckFailed
from civic_service_requests.product_store import DuckDbProductStore

JAN_1_TO_8 = (date(2025, 1, 1), date(2025, 1, 8))


def requests(*rows: dict) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {**dict.fromkeys(CONTRACT_SCHEMA), "created_at": datetime(2025, 1, 2), **row}
            for row in rows
        ],
        schema=CONTRACT_SCHEMA,
    )


STAGED = IntermediateBatch(
    rows=requests({"request_id": "1", "status": "Open"}), rejected=2, known_statuses=frozenset()
)


wired = make_pipeline_fixture(
    build_pipeline(
        DuckDbIntermediateStore(Path("never-read")), DuckDbProductStore(Path("never-written"))
    ),
    PublishProductContext,
    reads={INTERMEDIATE_BATCH: STAGED},
    scope="module",
)


def test_the_staged_interval_is_checked_into_a_report(wired):
    report = wired.catalog[QUALITY_REPORT]

    assert (report.passed, report.row_count, report.rejected) == (True, 1, 2)
    assert report.new_statuses == ["Open"]


def test_the_publish_receives_the_staged_batch_and_its_report(wired):
    assert wired.written == {
        INTERMEDIATE_BATCH: STAGED,
        QUALITY_REPORT: wired.catalog[QUALITY_REPORT],
    }


@pytest.fixture
def intermediate(tmp_path) -> DuckDbIntermediateStore:
    return DuckDbIntermediateStore(tmp_path / "civic.duckdb")


@pytest.fixture
def products(tmp_path) -> DuckDbProductStore:
    return DuckDbProductStore(tmp_path / "civic.duckdb")


def build(intermediate: DuckDbIntermediateStore, *rows: dict) -> None:
    intermediate.overwrite_window(
        *JAN_1_TO_8,
        build_run_id="build-1",
        source_run_id="raw-1",
        accepted=requests(*rows),
        rejects=pl.DataFrame(schema=REJECTS_SCHEMA),
    )


def published(products: DuckDbProductStore, sql: str) -> list[tuple]:
    with duckdb.connect(str(products.path), read_only=True) as con:
        return con.execute(sql).fetchall()


VIEW_ROWS = "select request_id, status from odp.civic_service_requests order by 1"


def test_publishing_twice_gives_the_same_published_rows(intermediate, products):
    build(
        intermediate, {"request_id": "1", "status": "Open"}, {"request_id": "2", "status": "Open"}
    )

    run(PublishProductContext(), intermediate, products)
    first = published(products, VIEW_ROWS)
    summary = run(PublishProductContext(), intermediate, products)

    assert published(products, VIEW_ROWS) == first == [("1", "Open"), ("2", "Open")]
    assert summary.published == 2
    assert summary.report.new_statuses == []


def test_a_failed_gate_leaves_the_published_data_in_place(intermediate, products):
    build(intermediate, {"request_id": "1", "status": "Open"})
    run(PublishProductContext(), intermediate, products)

    build(intermediate, {"request_id": "1", "status": "Closed", "latitude": 200.0})
    with pytest.raises(StepExecutionError) as stopped:
        run(PublishProductContext(), intermediate, products)

    assert isinstance(stopped.value.original, QualityCheckFailed)
    assert stopped.value.original.report.failures == {COORDINATES_OUT_OF_RANGE: 1}
    assert published(products, VIEW_ROWS) == [("1", "Open")]
    assert published(
        products, "select outcome from audit.quality_reports order by recorded_at"
    ) == [
        ("published",),
        ("failed",),
    ]


def test_an_interval_that_was_never_built_stops_publishes_nothing_and_is_recorded(
    intermediate, products
):
    with pytest.raises(StepExecutionError) as stopped:
        run(PublishProductContext(), intermediate, products)

    assert isinstance(stopped.value.original, QualityCheckFailed)
    assert stopped.value.original.report.failures == {INTERVAL_HAS_NO_ROWS: 1}
    assert (
        published(
            products,
            "select schema_name from information_schema.schemata where schema_name = 'odp'",
        )
        == []
    )
    assert published(
        products, "select outcome, failures ->> 'interval_has_no_rows' from audit.quality_reports"
    ) == [("failed", "1")]


def test_logs_carry_run_facts_but_no_row_payloads(intermediate, products, caplog):
    caplog.set_level("INFO")
    build(intermediate, {"request_id": "1", "problem_detail": "Café noise"})
    context = PublishProductContext()

    run(context, intermediate, products)

    assert context.run_id in caplog.text
    assert "2025-01-01" in caplog.text
    assert "Café" not in caplog.text
