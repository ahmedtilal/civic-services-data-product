from datetime import datetime

import polars as pl

from civic_service_requests.contract import CONTRACT_SCHEMA
from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import IntermediateBatch
from civic_service_requests.pipelines.publish_product.transform import (
    COORDINATES_OUT_OF_RANGE,
    DUPLICATE_REQUEST_ID,
    INTERVAL_HAS_NO_ROWS,
    MISSING_REQUIRED_FIELD,
    check_quality,
)

CREATED = datetime(2025, 1, 2)


def batch(*rows: dict, rejected: int = 0, known_statuses: frozenset[str] = frozenset()):
    frame = pl.DataFrame(
        [
            {**dict.fromkeys(CONTRACT_SCHEMA), "request_id": "1", "created_at": CREATED, **r}
            for r in rows
        ],
        schema=CONTRACT_SCHEMA,
    )
    return IntermediateBatch(rows=frame, rejected=rejected, known_statuses=known_statuses)


def check(staged: IntermediateBatch):
    return check_quality(PublishProductContext(), staged)


def test_clean_rows_pass_the_gate():
    report = check(batch({"request_id": "1"}, {"request_id": "2"}))

    assert report.passed
    assert report.row_count == 2
    assert report.failures == {}


def test_an_interval_with_no_rows_fails():
    assert check(batch()).failures == {INTERVAL_HAS_NO_ROWS: 1}


def test_a_missing_request_id_or_created_at_fails_per_row():
    report = check(
        batch({"request_id": None}, {"request_id": "2", "created_at": None}, {"request_id": "3"})
    )

    assert report.failures == {MISSING_REQUIRED_FIELD: 2}


def test_repeated_request_ids_fail_counting_the_extra_rows():
    report = check(batch({"request_id": "1"}, {"request_id": "1"}, {"request_id": "1"}))

    assert report.failures == {DUPLICATE_REQUEST_ID: 2}


def test_coordinates_outside_the_globe_fail_but_missing_ones_do_not():
    report = check(
        batch(
            {"request_id": "1", "latitude": 91.0, "longitude": 10.0},
            {"request_id": "2", "latitude": 40.0, "longitude": -181.0},
            {"request_id": "3", "latitude": None, "longitude": None},
            {"request_id": "4", "latitude": 90.0, "longitude": 180.0},
        )
    )

    assert report.failures == {COORDINATES_OUT_OF_RANGE: 2}


def test_null_rates_are_reported_not_enforced():
    report = check(
        batch(
            {"request_id": "1", "closed_at": CREATED, "latitude": 40.0, "longitude": -73.0},
            {"request_id": "2"},
            {"request_id": "3"},
            {"request_id": "4"},
        )
    )

    assert report.passed
    assert report.null_rates == {"closed_at": 0.75, "latitude": 0.75, "longitude": 0.75}


def test_statuses_not_yet_published_are_surfaced_not_rejected():
    report = check(
        batch(
            {"request_id": "1", "status": "Open"},
            {"request_id": "2", "status": "Escalated"},
            {"request_id": "3", "status": None},
            known_statuses=frozenset({"Open"}),
        )
    )

    assert report.passed
    assert report.new_statuses == ["Escalated"]


def test_the_report_carries_the_rejected_count_from_intermediate():
    assert check(batch({"request_id": "1"}, rejected=4)).rejected == 4
