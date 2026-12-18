from datetime import datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import IntermediateBatch
from civic_service_requests.pipelines.publish_product.transform import DUPLICATE_REQUEST_ID
from civic_service_requests.pipelines.publish_product.write import (
    QualityCheckFailed,
    make_publish_window,
)
from civic_service_requests.product_store import DuckDbProductStore
from civic_service_requests.quality_report import QualityReport

ROWS = pl.DataFrame(
    [
        {
            **dict.fromkeys(CONTRACT_SCHEMA),
            "request_id": "1",
            "created_at": datetime(2025, 1, 2),
            "status": "Open",
        }
    ],
    schema=CONTRACT_SCHEMA,
)
BATCH = IntermediateBatch(rows=ROWS, rejected=0, known_statuses=frozenset())
PASSED = QualityReport(row_count=1, failures={}, null_rates={}, new_statuses=[], rejected=0)
FAILED = QualityReport(
    row_count=1, failures={DUPLICATE_REQUEST_ID: 2}, null_rates={}, new_statuses=[], rejected=0
)


@pytest.fixture
def products(tmp_path: Path) -> DuckDbProductStore:
    return DuckDbProductStore(tmp_path / "civic.duckdb")


def schemas_and_outcomes(products: DuckDbProductStore) -> tuple[list[str], list[str]]:
    with duckdb.connect(str(products.path), read_only=True) as con:
        schemas = con.execute("select schema_name from information_schema.schemata").fetchall()
        outcomes = con.execute("select outcome from audit.quality_reports").fetchall()
    return [name for (name,) in schemas], [outcome for (outcome,) in outcomes]


def test_a_failed_gate_is_recorded_and_stops_the_publish(products):
    context = PublishProductContext()

    with pytest.raises(QualityCheckFailed) as stopped:
        make_publish_window(products)(context, BATCH, FAILED)

    schemas, outcomes = schemas_and_outcomes(products)
    assert stopped.value.report is FAILED
    assert str(stopped.value) == f"quality checks failed: {FAILED.failures}"
    assert outcomes == ["failed"]
    assert "odp" not in schemas


def test_a_passed_gate_publishes_the_rows_and_records_the_report(products):
    make_publish_window(products)(PublishProductContext(), BATCH, PASSED)

    _, outcomes = schemas_and_outcomes(products)
    assert products.published_statuses() == ["Open"]
    assert outcomes == ["published"]
