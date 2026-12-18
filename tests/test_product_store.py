from datetime import date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.product_store import FAILED, PUBLISHED, DuckDbProductStore
from civic_service_requests.quality_report import QualityReport

JAN_1_TO_8 = (date(2025, 1, 1), date(2025, 1, 8))
JAN_8_TO_15 = (date(2025, 1, 8), date(2025, 1, 15))


@pytest.fixture
def store(tmp_path: Path) -> DuckDbProductStore:
    return DuckDbProductStore(tmp_path / "civic.duckdb")


def requests(*rows: tuple[str | None, datetime, str]) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                **dict.fromkeys(CONTRACT_SCHEMA),
                "request_id": key,
                "created_at": at,
                "status": status,
            }
            for key, at, status in rows
        ],
        schema=CONTRACT_SCHEMA,
    )


def replace(store, window, rows, run="publish-1"):
    return store.replace_window(window[0], window[1], publish_run_id=run, rows=rows)


def query(store: DuckDbProductStore, sql: str) -> list[tuple]:
    with duckdb.connect(str(store.path), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_consumers_see_exactly_the_contract_columns(store):
    replace(store, JAN_1_TO_8, requests(("1", datetime(2025, 1, 2), "Open")))

    columns = query(
        store,
        "select column_name from information_schema.columns "
        "where table_schema = 'odp' and table_name = 'civic_service_requests' "
        "order by ordinal_position",
    )

    assert [name for (name,) in columns] == list(CONTRACT_SCHEMA)


def test_republishing_an_interval_replaces_it_and_leaves_other_intervals(store):
    replace(store, JAN_8_TO_15, requests(("9", datetime(2025, 1, 9), "Open")))
    replace(
        store,
        JAN_1_TO_8,
        requests(("1", datetime(2025, 1, 2), "Open"), ("2", datetime(2025, 1, 3), "Open")),
    )

    second = replace(
        store, JAN_1_TO_8, requests(("1", datetime(2025, 1, 2), "Closed")), run="publish-2"
    )

    assert (second.deleted, second.inserted) == (2, 1)
    assert query(store, "select request_id, status from odp.civic_service_requests order by 1") == [
        ("1", "Closed"),
        ("9", "Open"),
    ]


def test_a_request_that_moved_between_intervals_stays_unique(store):
    replace(store, JAN_1_TO_8, requests(("1", datetime(2025, 1, 7), "Open")))

    replace(store, JAN_8_TO_15, requests(("1", datetime(2025, 1, 8), "Open")))

    assert query(store, "select request_id, created_at from odp.civic_service_requests") == [
        ("1", datetime(2025, 1, 8))
    ]


def test_a_failed_replace_leaves_the_published_interval_intact(store):
    replace(store, JAN_1_TO_8, requests(("1", datetime(2025, 1, 2), "Open")))

    with pytest.raises(duckdb.Error):
        replace(
            store, JAN_1_TO_8, requests((None, datetime(2025, 1, 2), "Closed")), run="publish-2"
        )

    assert query(store, "select request_id, status from odp.civic_service_requests") == [
        ("1", "Open")
    ]


def test_published_statuses_are_the_distinct_values_in_the_snapshot(store):
    assert store.published_statuses() == []
    assert not store.path.exists()

    replace(
        store,
        JAN_1_TO_8,
        requests(("1", datetime(2025, 1, 2), "Open"), ("2", datetime(2025, 1, 3), "Closed")),
    )

    assert sorted(store.published_statuses()) == ["Closed", "Open"]


def test_a_first_publish_that_fails_leaves_no_view_behind(store):
    with pytest.raises(duckdb.Error):
        replace(store, JAN_1_TO_8, requests((None, datetime(2025, 1, 2), "Open")))

    assert query(
        store, "select count(*) from information_schema.tables where table_schema = 'odp'"
    ) == [(0,)]


def test_the_consumer_query_runs_read_only_against_the_published_view(store):
    rows = requests(("1", datetime(2025, 1, 2), "Open"), ("2", datetime(2025, 1, 3), "Open"))
    replace(store, JAN_1_TO_8, rows.with_columns(borough=pl.lit("BRONX")))
    sql = (Path(__file__).parent.parent / "queries/requests_by_month_and_borough.sql").read_text()

    assert query(store, sql) == [(date(2025, 1, 1), "BRONX", 2)]


def test_every_report_is_kept_with_its_outcome_and_counts(store):
    failed = QualityReport(
        row_count=3,
        failures={"duplicate_request_id": 2},
        null_rates={"closed_at": 0.5},
        new_statuses=["Escalated"],
        rejected=1,
    )
    passed = QualityReport(row_count=3, failures={}, null_rates={}, new_statuses=[], rejected=0)

    store.record_report(*JAN_1_TO_8, publish_run_id="publish-1", outcome=FAILED, report=failed)
    store.record_report(*JAN_1_TO_8, publish_run_id="publish-2", outcome=PUBLISHED, report=passed)

    assert query(
        store,
        "select publish_run_id, outcome, window_start, window_end, row_count, rejected, "
        "failures ->> 'duplicate_request_id', null_rates ->> 'closed_at', new_statuses ->> '$[0]' "
        "from audit.quality_reports order by 1",
    ) == [
        ("publish-1", FAILED, *JAN_1_TO_8, 3, 1, "2", "0.5", "Escalated"),
        ("publish-2", PUBLISHED, *JAN_1_TO_8, 3, 0, None, None, None),
    ]


def test_recording_a_report_publishes_nothing(store):
    store.record_report(
        *JAN_1_TO_8,
        publish_run_id="publish-1",
        outcome=FAILED,
        report=QualityReport(
            row_count=0,
            failures={"interval_has_no_rows": 1},
            null_rates={},
            new_statuses=[],
            rejected=0,
        ),
    )

    assert query(
        store, "select count(*) from information_schema.schemata where schema_name = 'odp'"
    ) == [(0,)]
