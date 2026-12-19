import re
from datetime import date, datetime

import polars as pl
import pytest

from civic_service_requests.bigquery_product_store import BigQueryProductStore
from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.product_store import FAILED, PUBLISHED
from civic_service_requests.quality_report import QualityReport
from civic_service_requests.warehouse import TableNotFoundError

WINDOW = (date(2025, 1, 1), date(2025, 1, 8))
VIEW = "civic_services_odp.civic_service_requests"


def rows() -> pl.DataFrame:
    row = {**dict.fromkeys(CONTRACT_SCHEMA), "request_id": "1", "created_at": datetime(2025, 1, 2)}
    return pl.DataFrame([row], schema=CONTRACT_SCHEMA)


def replace(store):
    return store.replace_window(*WINDOW, publish_run_id="publish-1", rows=rows())


@pytest.fixture
def store(warehouse) -> BigQueryProductStore:
    return BigQueryProductStore(warehouse)


def view_statements(warehouse) -> list[str]:
    return [sql for sql, _ in warehouse.runs() if f"VIEW {VIEW}" in sql]


def test_replace_swaps_the_interval_in_one_script_then_exposes_the_view(store, warehouse):
    warehouse.results["SELECT deleted"] = [{"deleted": 5}]

    result = replace(store)

    assert (result.deleted, result.inserted) == (5, 1)
    assert warehouse.loads()["civic_services_intermediate.load_published_rows"].equals(rows())
    script, params = next(
        (sql, params) for sql, params in warehouse.runs() if "BEGIN TRANSACTION" in sql
    )
    assert "ROLLBACK TRANSACTION" in script
    assert params == {
        "window_start": WINDOW[0],
        "window_end": WINDOW[1],
        "publish_run_id": "publish-1",
    }
    # Only a publish that committed may create or change what consumers read.
    assert "BEGIN TRANSACTION" in warehouse.runs()[-2][0]
    assert len(view_statements(warehouse)) == 1 and VIEW in warehouse.runs()[-1][0]


def test_a_failed_replace_leaves_the_view_untouched(store, warehouse):
    warehouse.failures["BEGIN TRANSACTION"] = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        replace(store)

    assert view_statements(warehouse) == []


def test_the_view_lists_exactly_the_contract_columns(store, warehouse):
    replace(store)

    (statement,) = view_statements(warehouse)
    selected = statement.split("SELECT", 1)[1].split("FROM", 1)[0]
    assert re.findall(r"\w+", selected) == list(CONTRACT_SCHEMA)


def test_statuses_published_so_far_and_empty_before_the_first_publish(store, warehouse):
    warehouse.results["DISTINCT status"] = [{"status": "Open"}, {"status": "Closed"}]
    assert store.published_statuses() == ["Open", "Closed"]

    warehouse.failures["DISTINCT status"] = TableNotFoundError("missing")
    assert store.published_statuses() == []


def test_reports_are_only_ever_added(store, warehouse):
    report = QualityReport(
        row_count=3,
        rejected=1,
        failures={"a": 1},
        null_rates={"status": 0.5},
        new_statuses=["Open"],
    )

    store.record_report(*WINDOW, publish_run_id="p-1", outcome=PUBLISHED, report=report)
    store.record_report(*WINDOW, publish_run_id="p-2", outcome=FAILED, report=report)

    statements = [sql for sql, _ in warehouse.runs()]
    assert not any(re.search(r"\b(DELETE|UPDATE|MERGE|TRUNCATE|DROP)\b", s) for s in statements)
    inserts = [params for sql, params in warehouse.runs() if "INSERT INTO" in sql]
    assert [p["publish_run_id"] for p in inserts] == ["p-1", "p-2"]
    assert inserts[0]["failures"] == '{"a": 1}'
    assert inserts[0]["null_rates"] == '{"status": 0.5}'
