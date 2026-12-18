from pathlib import Path

import duckdb
import polars as pl
import pytest
from masoora import StepExecutionError

from civic_service_requests.intermediate_store import DuckDbIntermediateStore
from civic_service_requests.pipelines import land_raw
from civic_service_requests.pipelines.build_intermediate import (
    BuildIntermediateContext,
    build_pipeline,
    run,
)
from civic_service_requests.pipelines.build_intermediate.pipeline import NORMALIZED, RAW_RUN
from civic_service_requests.pipelines.build_intermediate.read import (
    NoCompleteRun,
    RawPage,
    RawRun,
)
from civic_service_requests.raw_store import LocalRawStore

CSV = b"unique_key,created_date\n1,2025-01-02T00:00:00\n,2025-01-02T00:00:00\n"
RAW = RawRun(
    run_id="raw-run", pages=[RawPage(path="p", frame=pl.read_csv(CSV, infer_schema=False))]
)


# make_pipeline_fixture has no scope option, so this runs the testable pipeline itself, once.
@pytest.fixture(scope="module")
def wired():
    pipeline = build_pipeline(
        LocalRawStore(Path("never-read")), DuckDbIntermediateStore(Path("never-written"))
    )
    return pipeline.to_testable(reads={RAW_RUN: RAW}).run(BuildIntermediateContext())


def test_pages_are_normalized_into_accepted_rows_and_rejects(wired):
    normalized = wired.catalog[NORMALIZED]

    assert normalized.accepted["request_id"].to_list() == ["1"]
    assert normalized.rejects["reason"].to_list() == ["missing_unique_key"]


def test_the_overwrite_receives_the_raw_run_and_the_normalized_rows(wired):
    assert wired.written == {RAW_RUN: RAW, NORMALIZED: wired.catalog[NORMALIZED]}


@pytest.fixture
def intermediate(tmp_path) -> DuckDbIntermediateStore:
    return DuckDbIntermediateStore(tmp_path / "civic.duckdb")


def rows(intermediate: DuckDbIntermediateStore, sql: str) -> list[tuple]:
    with duckdb.connect(str(intermediate.path), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_building_twice_gives_the_same_intermediate_rows(
    make_source, make_context, store, intermediate
):
    land_raw.run(make_context(), make_source([1, 2, 3]), store)

    run(BuildIntermediateContext(), store, intermediate)
    first = rows(
        intermediate,
        "select request_id, source_run_id from intermediate.service_requests order by 1",
    )
    run(BuildIntermediateContext(), store, intermediate)

    assert (
        rows(
            intermediate,
            "select request_id, source_run_id from intermediate.service_requests order by 1",
        )
        == first
    )
    assert len(first) == 3


def test_a_newer_landing_corrects_intermediate_and_removes_dropped_requests(
    make_source, make_context, store, intermediate
):
    land_raw.run(make_context(), make_source([1, 2, 3]), store)
    run(BuildIntermediateContext(), store, intermediate)

    newer = land_raw.run(make_context(), make_source([1, 2]), store)
    run(BuildIntermediateContext(), store, intermediate)

    assert rows(
        intermediate,
        "select request_id, source_run_id from intermediate.service_requests order by 1",
    ) == [
        ("1", newer.run_id),
        ("2", newer.run_id),
    ]


def test_summary_reports_what_was_accepted_and_rejected(make_context, store, intermediate):
    page = b"unique_key,created_date\n1,2025-01-02T00:00:00\n,2025-01-02T00:00:00\n3,bad\n"
    manifest_source = _ByteSource(page)
    land_raw.run(make_context(page_size=10), manifest_source, store)

    summary = run(BuildIntermediateContext(), store, intermediate)

    assert (summary.accepted, summary.rejected) == (1, 2)
    assert summary.rejects_by_reason == {"missing_unique_key": 1, "unparseable_created_date": 1}


def test_a_window_with_no_complete_run_stops_and_leaves_intermediate_alone(store, intermediate):
    with pytest.raises(StepExecutionError) as stopped:
        run(BuildIntermediateContext(), store, intermediate)

    assert isinstance(stopped.value.original, NoCompleteRun)
    assert not intermediate.path.exists()


def test_logs_carry_run_facts_but_no_row_payloads(
    make_source, make_context, store, intermediate, caplog
):
    caplog.set_level("INFO")
    land_raw.run(make_context(), make_source([1]), store)
    context = BuildIntermediateContext()

    run(context, store, intermediate)

    assert context.run_id in caplog.text
    assert "2025-01-01" in caplog.text
    assert "Café" not in caplog.text


class _ByteSource:
    source_url = "https://fake.example/311.csv"

    def __init__(self, page: bytes) -> None:
        self.page = page

    def count(self, start, end) -> int:
        return 3

    def fetch_page(self, start, end, offset, limit) -> bytes:
        return self.page if offset == 0 else b"unique_key,created_date\n"

    def close(self) -> None:
        pass
