import logging
import time
from dataclasses import dataclass

from masoora import Pipeline, PipelineBuilder, StepExecutionError

from civic_service_requests.intermediate_store import IntermediateStore
from civic_service_requests.pipelines.build_intermediate.context import BuildIntermediateContext
from civic_service_requests.pipelines.build_intermediate.read import make_read_latest_run
from civic_service_requests.pipelines.build_intermediate.transform import (
    Normalized,
    normalize_run,
)
from civic_service_requests.pipelines.build_intermediate.write import make_overwrite_window
from civic_service_requests.raw_store import RawStore

RAW_RUN = "raw_run"
NORMALIZED = "normalized"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BuildSummary:
    source_run_id: str
    accepted: int
    rejected: int
    rejects_by_reason: dict[str, int]
    duplicates_dropped: int


def build_pipeline(
    raw: RawStore, intermediate: IntermediateStore
) -> Pipeline[BuildIntermediateContext]:
    return (
        PipelineBuilder[BuildIntermediateContext]()
        .with_read_step(make_read_latest_run(raw), output=RAW_RUN)
        .with_transform_step(normalize_run, inputs=[RAW_RUN], output=NORMALIZED)
        .with_write_step(make_overwrite_window(intermediate), inputs=[RAW_RUN, NORMALIZED])
        .build()
    )


def run(
    context: BuildIntermediateContext, raw: RawStore, intermediate: IntermediateStore
) -> BuildSummary:
    """Overwrite the context's window in intermediate from the latest complete raw run.

    Logs run facts, never row payloads. Raises StepExecutionError if the build stops; intermediate
    then keeps its previous rows for the window.
    """
    bounds = f"{context.window_start}..{context.window_end}"
    logger.info("run_id=%s bounds=%s started", context.run_id, bounds)
    began = time.monotonic()
    try:
        catalog = build_pipeline(raw, intermediate).run(context)
    except StepExecutionError as exc:
        logger.error(
            "run_id=%s bounds=%s outcome=failed error=%s duration=%.1fs",
            context.run_id,
            bounds,
            type(exc.original).__name__,
            time.monotonic() - began,
        )
        raise
    normalized: Normalized = catalog[NORMALIZED]
    summary = BuildSummary(
        source_run_id=catalog[RAW_RUN].run_id,
        accepted=normalized.accepted.height,
        rejected=normalized.rejects.height,
        rejects_by_reason={
            reason: count
            for reason, count in normalized.rejects["reason"].value_counts().iter_rows()
        },
        duplicates_dropped=normalized.duplicates_dropped,
    )
    logger.info(
        "run_id=%s bounds=%s outcome=complete source_run_id=%s accepted=%d rejected=%d "
        "duplicates_dropped=%d duration=%.1fs",
        context.run_id,
        bounds,
        summary.source_run_id,
        summary.accepted,
        summary.rejected,
        summary.duplicates_dropped,
        time.monotonic() - began,
    )
    return summary
