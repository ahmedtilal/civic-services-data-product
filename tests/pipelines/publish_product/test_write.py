from datetime import datetime
from pathlib import Path

import polars as pl
import pytest

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import IntermediateBatch
from civic_service_requests.pipelines.publish_product.transform import (
    DUPLICATE_REQUEST_ID,
    QualityReport,
)
from civic_service_requests.pipelines.publish_product.write import (
    QualityCheckFailed,
    make_publish_window,
)
from civic_service_requests.product_store import DuckDbProductStore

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
STAGED = IntermediateBatch(rows=ROWS, rejected=0, known_statuses=frozenset())
PASSED = QualityReport(row_count=1, failures={}, null_rates={}, new_statuses=[], rejected=0)
FAILED = QualityReport(
    row_count=1, failures={DUPLICATE_REQUEST_ID: 2}, null_rates={}, new_statuses=[], rejected=0
)


@pytest.fixture
def products(tmp_path: Path) -> DuckDbProductStore:
    return DuckDbProductStore(tmp_path / "civic.duckdb")


def test_a_failed_gate_stops_the_publish_and_writes_nothing(products):
    with pytest.raises(QualityCheckFailed) as stopped:
        make_publish_window(products)(PublishProductContext(), STAGED, FAILED)

    assert stopped.value.report is FAILED
    assert str(stopped.value) == f"quality checks failed: {FAILED.failures}"
    assert not products.path.exists()


def test_a_passed_gate_publishes_the_staged_rows(products):
    make_publish_window(products)(PublishProductContext(), STAGED, PASSED)

    assert products.published_statuses() == ["Open"]
