from datetime import datetime

import polars as pl

from civic_service_requests.pipelines.build_intermediate.read import RawPage
from civic_service_requests.pipelines.build_intermediate.transform import (
    MISSING_KEY,
    UNPARSEABLE_CREATED,
    normalize,
)


def page(path: str, csv: str) -> RawPage:
    return RawPage(path=path, frame=pl.read_csv(csv.encode(), infer_schema=False))


FULL_HEADER = (
    "unique_key,created_date,closed_date,agency,complaint_type,descriptor,"
    "status,borough,latitude,longitude"
)


def test_fields_are_renamed_and_typed_to_the_contract():
    result = normalize(
        [
            page(
                "run/page-00000.csv",
                f"{FULL_HEADER}\n"
                "7,2025-01-02T03:04:05.000,2025-01-03T00:00:00.000,NYPD,Noise,Loud,"
                "Closed,BROOKLYN,40.5,-73.9\n",
            )
        ]
    )

    assert result.accepted.to_dicts() == [
        {
            "request_id": "7",
            "created_at": datetime(2025, 1, 2, 3, 4, 5),
            "closed_at": datetime(2025, 1, 3),
            "agency_code": "NYPD",
            "problem_category": "Noise",
            "problem_detail": "Loud",
            "status": "Closed",
            "borough": "BROOKLYN",
            "latitude": 40.5,
            "longitude": -73.9,
        }
    ]


def test_empty_values_become_null_and_absent_columns_are_null():
    result = normalize(
        [page("p", "unique_key,created_date,closed_date,agency\n1,2025-01-02T00:00:00,,  \n")]
    )

    row = result.accepted.to_dicts()[0]
    assert (row["closed_at"], row["agency_code"], row["latitude"]) == (None, None, None)


def test_rows_without_a_key_or_a_parseable_created_date_are_rejected_with_a_position():
    result = normalize(
        [
            page(
                "run/page-00000.csv",
                "unique_key,created_date\n1,2025-01-02T00:00:00\n,2025-01-02T00:00:00\n3,not-a-date\n4,\n",
            )
        ]
    )

    assert result.accepted["request_id"].to_list() == ["1"]
    assert result.rejects.to_dicts() == [
        {
            "page_path": "run/page-00000.csv",
            "row_number": 2,
            "unique_key": None,
            "reason": MISSING_KEY,
        },
        {
            "page_path": "run/page-00000.csv",
            "row_number": 3,
            "unique_key": "3",
            "reason": UNPARSEABLE_CREATED,
        },
        {
            "page_path": "run/page-00000.csv",
            "row_number": 4,
            "unique_key": "4",
            "reason": UNPARSEABLE_CREATED,
        },
    ]


def test_a_request_repeated_across_pages_keeps_its_last_occurrence():
    result = normalize(
        [
            page("a", "unique_key,created_date,status\n1,2025-01-02T00:00:00,Open\n"),
            page("b", "unique_key,created_date,status\n1,2025-01-02T00:00:00,Closed\n"),
        ]
    )

    assert result.accepted.select("request_id", "status").to_dicts() == [
        {"request_id": "1", "status": "Closed"}
    ]
    assert result.duplicates_dropped == 1


def test_no_pages_gives_empty_typed_results():
    result = normalize([])

    assert result.accepted.height == 0
    assert result.accepted.schema["created_at"] == pl.Datetime
    assert result.rejects.height == 0
