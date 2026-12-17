from datetime import date

import pytest
from masoora import StepExecutionError

from civic_service_requests.pipelines import land_raw
from civic_service_requests.pipelines.build_intermediate import BuildIntermediateContext
from civic_service_requests.pipelines.build_intermediate.read import (
    NoCompleteRun,
    PageIntegrityError,
    make_read_latest_run,
)


@pytest.fixture
def land(make_source, make_context, store):
    def land_batch(keys, **context_options):
        return land_raw.run(make_context(**context_options), make_source(keys), store)

    return land_batch


def read(store, **options):
    return make_read_latest_run(store)(BuildIntermediateContext(**options))


def test_reads_the_latest_complete_run_for_exactly_the_requested_window(land, store):
    land([1])
    newest = land([1, 2, 3])
    land([9], window_start=date(2025, 2, 1), window_end=date(2025, 2, 8))

    run = read(store, window_start=date(2025, 1, 1), window_end=date(2025, 1, 8))

    assert run.run_id == newest.run_id
    assert sum(page.frame.height for page in run.pages) == 3
    assert [page.path for page in run.pages] == [page.path for page in newest.pages]


def test_an_incomplete_run_is_ignored(land, make_source, make_context, store):
    complete = land([1])
    with pytest.raises(StepExecutionError):
        land_raw.run(make_context(), make_source([1, 2], fail_pages={0: 1}), store)

    assert read(store).run_id == complete.run_id


def test_no_complete_run_for_the_window_is_an_error(land, store):
    land([1], window_start=date(2025, 2, 1), window_end=date(2025, 2, 8))

    with pytest.raises(NoCompleteRun):
        read(store, window_start=date(2025, 1, 1), window_end=date(2025, 1, 8))


def test_a_page_that_no_longer_matches_its_manifest_is_refused(land, store):
    manifest = land([1, 2])
    page = store.root / manifest.pages[0].path
    page.write_bytes(page.read_bytes() + b"3,2025-01-02T00:00:00,tampered\n")

    with pytest.raises(PageIntegrityError):
        read(store)
