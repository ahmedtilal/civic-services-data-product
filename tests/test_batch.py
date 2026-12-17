from datetime import date

import pytest
from pydantic import ValidationError

from civic_service_requests.batch import BatchContext


@pytest.mark.parametrize("window_end", [date(2025, 1, 8), date(2025, 1, 7)])
def test_empty_or_reversed_window_is_rejected(window_end):
    with pytest.raises(ValidationError):
        BatchContext(window_start=date(2025, 1, 8), window_end=window_end)
