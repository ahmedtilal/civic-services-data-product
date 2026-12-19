from datetime import date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from civic_service_requests.intermediate_store import DuckDbIntermediateStore
from civic_service_requests.pipelines.build_intermediate.transform import (
    ACCEPTED_SCHEMA,
    REJECTS_SCHEMA,
)

JAN_1_TO_8 = (date(2025, 1, 1), date(2025, 1, 8))
JAN_8_TO_15 = (date(2025, 1, 8), date(2025, 1, 15))


@pytest.fixture
def store(tmp_path: Path) -> DuckDbIntermediateStore:
    return DuckDbIntermediateStore(tmp_path / "civic.duckdb")


def accepted(*rows: tuple[str | None, datetime, str]) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                **dict.fromkeys(ACCEPTED_SCHEMA),
                "request_id": key,
                "created_at": at,
                "status": status,
            }
            for key, at, status in rows
        ],
        schema=ACCEPTED_SCHEMA,
    )


def rejects(*reasons: str) -> pl.DataFrame:
    return pl.DataFrame(
        [
            {
                "page_path": "run/page-00000.csv",
                "row_number": n,
                "unique_key": None,
                "reason": reason,
            }
            for n, reason in enumerate(reasons, start=1)
        ],
        schema=REJECTS_SCHEMA,
    )


def overwrite(store, window, rows, bad=None, run="run-1"):
    return store.overwrite_window(
        window[0],
        window[1],
        build_run_id="build-1",
        source_run_id=run,
        accepted=rows,
        rejects=bad if bad is not None else rejects(),
    )


def query(store: DuckDbIntermediateStore, sql: str) -> list[tuple]:
    with duckdb.connect(str(store.path), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_rerunning_an_interval_gives_the_same_rows(store):
    rows = accepted(("1", datetime(2025, 1, 2), "Open"), ("2", datetime(2025, 1, 3), "Open"))

    first = overwrite(store, JAN_1_TO_8, rows)
    second = overwrite(store, JAN_1_TO_8, rows, run="run-2")

    assert (first.deleted, first.inserted) == (0, 2)
    assert (second.deleted, second.inserted) == (2, 2)
    assert query(
        store, "select request_id, source_run_id from intermediate.service_requests order by 1"
    ) == [
        ("1", "run-2"),
        ("2", "run-2"),
    ]


def test_a_rerun_takes_corrected_values_and_drops_rows_the_source_no_longer_has(store):
    overwrite(
        store,
        JAN_1_TO_8,
        accepted(("1", datetime(2025, 1, 2), "Open"), ("2", datetime(2025, 1, 3), "Open")),
    )

    overwrite(store, JAN_1_TO_8, accepted(("1", datetime(2025, 1, 2), "Closed")), run="run-2")

    assert query(store, "select request_id, status from intermediate.service_requests") == [
        ("1", "Closed")
    ]


def test_other_intervals_are_untouched(store):
    overwrite(
        store,
        JAN_8_TO_15,
        accepted(("9", datetime(2025, 1, 9), "Open")),
        bad=rejects("missing_unique_key"),
    )

    overwrite(store, JAN_1_TO_8, accepted(("1", datetime(2025, 1, 2), "Open")))

    assert query(store, "select request_id from intermediate.service_requests order by 1") == [
        ("1",),
        ("9",),
    ]
    assert query(store, "select count(*) from intermediate.rejects") == [(1,)]


def test_a_request_that_moved_between_intervals_stays_unique(store):
    overwrite(store, JAN_1_TO_8, accepted(("1", datetime(2025, 1, 7), "Open")))

    overwrite(store, JAN_8_TO_15, accepted(("1", datetime(2025, 1, 8), "Open")))

    assert query(store, "select request_id, created_at from intermediate.service_requests") == [
        ("1", datetime(2025, 1, 8))
    ]


def test_a_failed_overwrite_leaves_the_old_interval_intact(store):
    overwrite(
        store,
        JAN_1_TO_8,
        accepted(("1", datetime(2025, 1, 2), "Open")),
        bad=rejects("missing_unique_key"),
    )

    with pytest.raises(duckdb.Error):
        overwrite(store, JAN_1_TO_8, accepted((None, datetime(2025, 1, 2), "Closed")), run="run-2")

    assert query(
        store, "select request_id, status, source_run_id from intermediate.service_requests"
    ) == [("1", "Open", "run-1")]
    assert query(store, "select count(*) from intermediate.rejects") == [(1,)]


def test_rejects_are_replaced_for_the_interval_and_carry_no_payload(store):
    overwrite(
        store, JAN_1_TO_8, accepted(), bad=rejects("missing_unique_key", "unparseable_created_date")
    )

    overwrite(store, JAN_1_TO_8, accepted(), bad=rejects("missing_unique_key"), run="run-2")

    assert query(
        store, "select source_run_id, page_path, row_number, reason from intermediate.rejects"
    ) == [("run-2", "run/page-00000.csv", 1, "missing_unique_key")]


def test_reading_an_interval_returns_only_its_rows_and_its_reject_count(store):
    overwrite(
        store,
        JAN_1_TO_8,
        accepted(("1", datetime(2025, 1, 2), "Open")),
        bad=rejects("missing_unique_key"),
    )
    overwrite(
        store,
        JAN_8_TO_15,
        accepted(("9", datetime(2025, 1, 9), "Open")),
        bad=rejects("missing_unique_key", "unparseable_created_date"),
    )

    staged = store.read_window(*JAN_1_TO_8)

    assert staged.rows["request_id"].to_list() == ["1"]
    assert staged.rows.columns == list(ACCEPTED_SCHEMA)
    assert staged.rejected == 1


def test_reading_a_store_that_was_never_built_is_empty_and_creates_nothing(store):
    staged = store.read_window(*JAN_1_TO_8)

    assert staged.rows.height == 0
    assert staged.rejected == 0
    assert not store.path.exists()
