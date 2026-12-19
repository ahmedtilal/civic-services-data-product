from datetime import date, datetime

import pytest

from civic_service_requests.warehouse import _parameter


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        # A datetime is also a date, so a wrong check order would send it as DATE and lose the time.
        (datetime(2025, 1, 2, 3, 4), "DATETIME"),
        (date(2025, 1, 2), "DATE"),
        (3, "INT64"),
        (0.5, "FLOAT64"),
        ("text", "STRING"),
    ],
)
def test_query_parameters_keep_their_bigquery_type(value, kind):
    assert _parameter("p", value).type_ == kind
