from datetime import UTC, date, datetime

import duckdb
import pytest
from masoora import StepExecutionError

from civic_service_requests.daily import DailyRunFailed, daily_window, run_daily, source_today
from civic_service_requests.intermediate_store import DuckDbIntermediateStore
from civic_service_requests.pipelines import land_raw, publish_product
from civic_service_requests.product_store import DuckDbProductStore
from civic_service_requests.raw_store import LocalRawStore


@pytest.mark.parametrize(
    ("as_of", "lookback_days", "expected"),
    [
        (date(2025, 1, 5), 3, (date(2025, 1, 2), date(2025, 1, 5))),
        (date(2025, 3, 1), 1, (date(2025, 2, 28), date(2025, 3, 1))),
    ],
)
def test_the_window_ends_before_today_and_reaches_back_the_lookback(as_of, lookback_days, expected):
    assert daily_window(as_of, lookback_days) == expected


def test_one_run_lands_builds_and_publishes_the_same_window(make_source, tmp_path):
    db_path = tmp_path / "civic.duckdb"
    source = make_source([1, 2])

    summary = run_daily(
        as_of=date(2025, 1, 5),
        lookback_days=3,
        source=source,
        raw=LocalRawStore(tmp_path / "raw"),
        intermediate=DuckDbIntermediateStore(db_path),
        products=DuckDbProductStore(db_path),
    )

    assert (summary.window_start, summary.window_end) == (date(2025, 1, 2), date(2025, 1, 5))
    assert summary.landed.total_rows == 2
    assert summary.built.accepted == 2
    assert summary.published.published == 2
    with duckdb.connect(str(db_path), read_only=True) as connection:
        published = connection.execute("SELECT count(*) FROM odp.civic_service_requests").fetchone()
    assert published == (2,)


def test_a_failed_landing_names_its_stage_and_runs_nothing_after_it(make_source, tmp_path):
    db_path = tmp_path / "civic.duckdb"

    with pytest.raises(DailyRunFailed) as failure:
        run_daily(
            as_of=date(2025, 1, 5),
            lookback_days=3,
            source=make_source([1, 2], fail_pages={0: 1}),
            raw=LocalRawStore(tmp_path / "raw"),
            intermediate=DuckDbIntermediateStore(db_path),
            products=DuckDbProductStore(db_path),
        )

    assert failure.value.stage == land_raw.STAGE
    assert isinstance(failure.value.__cause__, StepExecutionError)
    assert not db_path.exists()


def test_a_publish_that_stops_names_the_publish_stage(make_source, tmp_path):
    db_path = tmp_path / "civic.duckdb"

    with pytest.raises(DailyRunFailed) as failure:
        run_daily(
            as_of=date(2025, 1, 5),
            lookback_days=3,
            source=make_source([]),
            raw=LocalRawStore(tmp_path / "raw"),
            intermediate=DuckDbIntermediateStore(db_path),
            products=DuckDbProductStore(db_path),
        )

    assert failure.value.stage == publish_product.STAGE


def test_today_is_the_new_york_date_because_the_source_dates_are_local():
    just_after_utc_midnight = datetime(2025, 1, 5, 3, 0, tzinfo=UTC)

    assert source_today(just_after_utc_midnight) == date(2025, 1, 4)
