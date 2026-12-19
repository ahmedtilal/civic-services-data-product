import json
import logging
import os
from typing import Any

from civic_service_requests.batch import BatchContext

LOG_FORMAT_ENV = "CIVIC_LOG_FORMAT"
FAILURE_OUTCOMES = frozenset({"failed", "incomplete"})
FIELDS = "run_fields"
# Set by Cloud Run Jobs; they tie a log line to one execution and task attempt.
CLOUD_RUN_FIELDS = {"CLOUD_RUN_EXECUTION": "execution", "CLOUD_RUN_TASK_ATTEMPT": "task_attempt"}
TEXT_FORMAT = "%(asctime)s %(levelname)s %(message)s"


class JsonFormatter(logging.Formatter):
    """One JSON object per line, with the `severity` and `message` keys Cloud Logging reads."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {"severity": record.levelname, "message": record.getMessage()}
        entry.update(getattr(record, FIELDS, {}))
        return json.dumps(entry, default=str)


def log_run(
    logger: logging.Logger,
    stage: str,
    context: BatchContext,
    outcome: str,
    duration: float | None = None,
    **counts: str | int,
) -> None:
    """Log run facts for one stage: IDs, bounds, outcome, counts and duration, never row content."""
    fields: dict[str, Any] = {
        "stage": stage,
        "run_id": context.run_id,
        "window_start": context.window_start.isoformat(),
        "window_end": context.window_end.isoformat(),
        "outcome": outcome,
        **counts,
    }
    for variable, name in CLOUD_RUN_FIELDS.items():
        if variable in os.environ:
            fields[name] = os.environ[variable]
    parts = [f"{key}={value}" for key, value in [("outcome", outcome), *counts.items()]]
    if duration is not None:
        fields["duration_s"] = round(duration, 1)
        parts.append(f"duration={duration:.1f}s")
    bounds = f"{fields['window_start']}..{fields['window_end']}"
    level = logging.ERROR if outcome in FAILURE_OUTCOMES else logging.INFO
    logger.log(
        level,
        "run_id=%s bounds=%s %s",
        context.run_id,
        bounds,
        " ".join(parts),
        extra={FIELDS: fields},
    )


def configure_logging() -> None:
    """Log JSON when CIVIC_LOG_FORMAT=json (the Cloud Run Job), readable text otherwise."""
    handler = logging.StreamHandler()
    if os.environ.get(LOG_FORMAT_ENV) == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(TEXT_FORMAT))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # httpx logs each request URL at INFO; run logs carry only run facts.
    logging.getLogger("httpx").setLevel(logging.WARNING)
