import logging
from collections.abc import Callable

from civic_service_requests.intermediate_store import IntermediateStore
from civic_service_requests.pipelines.build_intermediate.context import BuildIntermediateContext
from civic_service_requests.pipelines.build_intermediate.read import RawRun
from civic_service_requests.pipelines.build_intermediate.transform import Normalized

logger = logging.getLogger(__name__)


def make_overwrite_window(
    intermediate: IntermediateStore,
) -> Callable[[BuildIntermediateContext, RawRun, Normalized], None]:
    def overwrite_window(
        context: BuildIntermediateContext, run: RawRun, normalized: Normalized
    ) -> None:
        result = intermediate.overwrite_window(
            context.window_start,
            context.window_end,
            build_run_id=context.run_id,
            source_run_id=run.run_id,
            accepted=normalized.accepted,
            rejects=normalized.rejects,
        )
        logger.info(
            "run_id=%s source_run_id=%s deleted=%d inserted=%d",
            context.run_id,
            run.run_id,
            result.deleted,
            result.inserted,
        )

    return overwrite_window
