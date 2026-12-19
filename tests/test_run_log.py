import io
import json
import logging

import pytest

from civic_service_requests.batch import BatchContext
from civic_service_requests.run_log import JsonFormatter, log_run


@pytest.fixture
def lines():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("test_run_log")
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False

    def read() -> list[dict]:
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    return logger, read


def test_a_completed_stage_is_one_json_line_of_run_facts(lines):
    logger, read = lines
    context = BatchContext()

    log_run(logger, "land-raw", context, "complete", duration=1.234, rows=2)

    assert read() == [
        {
            "severity": "INFO",
            "message": f"run_id={context.run_id} bounds=2025-01-01..2025-01-08 "
            "outcome=complete rows=2 duration=1.2s",
            "stage": "land-raw",
            "run_id": context.run_id,
            "window_start": "2025-01-01",
            "window_end": "2025-01-08",
            "outcome": "complete",
            "duration_s": 1.2,
            "rows": 2,
        }
    ]


def test_a_failed_stage_is_logged_as_an_error(lines):
    logger, read = lines

    log_run(logger, "publish-product", BatchContext(), "failed", duration=0.5, error="GateFailed")

    (line,) = read()
    assert (line["severity"], line["outcome"], line["error"]) == ("ERROR", "failed", "GateFailed")


def test_cloud_run_execution_and_attempt_are_logged_when_present(lines, monkeypatch):
    logger, read = lines
    monkeypatch.setenv("CLOUD_RUN_EXECUTION", "civic-data-daily-abc12")
    monkeypatch.setenv("CLOUD_RUN_TASK_ATTEMPT", "0")

    log_run(logger, "land-raw", BatchContext(), "started")

    (line,) = read()
    assert (line["execution"], line["task_attempt"]) == ("civic-data-daily-abc12", "0")
