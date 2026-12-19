from datetime import date, datetime

import polars as pl
import pytest

from civic_service_requests.bigquery_intermediate_store import BigQueryIntermediateStore
from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.warehouse import TableNotFoundError

WINDOW = (date(2025, 1, 1), date(2025, 1, 8))
REJECT_SCHEMA = {
    "page_path": pl.String,
    "row_number": pl.Int64,
    "unique_key": pl.String,
    "reason": pl.String,
}


def accepted() -> pl.DataFrame:
    row = {**dict.fromkeys(CONTRACT_SCHEMA), "request_id": "1", "created_at": datetime(2025, 1, 2)}
    return pl.DataFrame([row], schema=CONTRACT_SCHEMA)


def rejects() -> pl.DataFrame:
    return pl.DataFrame(
        [{"page_path": "run/page-0.csv", "row_number": 3, "unique_key": None, "reason": "x"}],
        schema=REJECT_SCHEMA,
    )


def overwrite(store, **overrides):
    options = {
        "build_run_id": "build-1",
        "source_run_id": "raw-1",
        "accepted": accepted(),
        "rejects": rejects(),
        **overrides,
    }
    return store.overwrite_window(*WINDOW, **options)


@pytest.fixture
def store(warehouse) -> BigQueryIntermediateStore:
    return BigQueryIntermediateStore(warehouse)


def test_overwrite_stages_the_frames_then_replaces_the_interval_in_one_script(store, warehouse):
    warehouse.results["SELECT deleted"] = [{"deleted": 4}]

    result = overwrite(store)

    assert (result.deleted, result.inserted) == (4, 1)
    loads = warehouse.loads()
    assert sorted(loads) == [
        "civic_services_intermediate.load_accepted",
        "civic_services_intermediate.load_rejects",
    ]
    assert loads["civic_services_intermediate.load_accepted"].equals(accepted())
    assert loads["civic_services_intermediate.load_rejects"].equals(rejects())
    # Staging must be finished before the replace reads it, and the replace is the last job.
    kinds = [kind for kind, _, _ in warehouse.events]
    assert kinds.index("run") < kinds.index("load")  # tables are created first
    assert kinds[-1] == "run"
    script, params = warehouse.runs()[-1]
    assert params == {
        "window_start": WINDOW[0],
        "window_end": WINDOW[1],
        "build_run_id": "build-1",
        "source_run_id": "raw-1",
    }
    # The rollback is what keeps the earlier interval when any statement fails.
    assert "BEGIN TRANSACTION" in script
    assert "ROLLBACK TRANSACTION" in script


def test_a_failed_replace_raises_and_nothing_else_runs(store, warehouse):
    warehouse.failures["BEGIN TRANSACTION"] = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        overwrite(store)

    assert "BEGIN TRANSACTION" in warehouse.runs()[-1][0]


def test_read_window_returns_the_contract_columns_and_the_reject_count(store, warehouse):
    warehouse.results["FROM civic_services_intermediate.service_requests"] = [
        {**dict.fromkeys(CONTRACT_SCHEMA), "request_id": "1", "created_at": datetime(2025, 1, 2)}
    ]
    warehouse.results["rejected"] = [{"rejected": 2}]

    window = store.read_window(*WINDOW)

    assert window.rows.equals(accepted())
    assert window.rejected == 2
    assert all(
        params == {"window_start": WINDOW[0], "window_end": WINDOW[1]}
        for _, params in warehouse.runs()
    )


def test_a_store_that_was_never_built_reads_as_empty(store, warehouse):
    warehouse.failures["civic_services_intermediate"] = TableNotFoundError("missing")

    window = store.read_window(*WINDOW)

    assert window.rows.is_empty()
    assert window.rows.schema == pl.DataFrame(schema=CONTRACT_SCHEMA).schema
    assert window.rejected == 0
