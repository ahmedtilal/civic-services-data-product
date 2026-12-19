import logging
import time
from dataclasses import dataclass

from masoora import Pipeline, PipelineBuilder, StepExecutionError

from civic_service_requests.intermediate_store import IntermediateStore
from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import make_read_intermediate_window
from civic_service_requests.pipelines.publish_product.transform import QualityReport, check_quality
from civic_service_requests.pipelines.publish_product.write import (
    QualityCheckFailed,
    make_publish_window,
)
from civic_service_requests.product_store import ProductStore
from civic_service_requests.run_log import log_run

INTERMEDIATE_BATCH = "staged_batch"
QUALITY_REPORT = "quality_report"
STAGE = "publish-product"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PublishSummary:
    published: int
    report: QualityReport


def build_pipeline(
    intermediate: IntermediateStore, products: ProductStore
) -> Pipeline[PublishProductContext]:
    return (
        PipelineBuilder[PublishProductContext]()
        .with_read_step(
            make_read_intermediate_window(intermediate, products), output=INTERMEDIATE_BATCH
        )
        .with_transform_step(check_quality, inputs=[INTERMEDIATE_BATCH], output=QUALITY_REPORT)
        .with_write_step(make_publish_window(products), inputs=[INTERMEDIATE_BATCH, QUALITY_REPORT])
        .build()
    )


def run(
    context: PublishProductContext, intermediate: IntermediateStore, products: ProductStore
) -> PublishSummary:
    """Publish the context's interval from intermediate if it passes the quality gate.

    Logs run facts, never row payloads. Raises StepExecutionError if the publish stops, with
    QualityCheckFailed as `.original` when the gate failed; the published data is then unchanged.
    """
    log_run(logger, STAGE, context, "started")
    began = time.monotonic()
    try:
        catalog = build_pipeline(intermediate, products).run(context)
    except StepExecutionError as exc:
        failures = (
            exc.original.report.failures if isinstance(exc.original, QualityCheckFailed) else {}
        )
        log_run(
            logger,
            STAGE,
            context,
            "failed",
            time.monotonic() - began,
            error=type(exc.original).__name__,
            failures=",".join(sorted(failures)),
        )
        raise
    report: QualityReport = catalog[QUALITY_REPORT]
    log_run(
        logger,
        STAGE,
        context,
        "complete",
        time.monotonic() - began,
        published=report.row_count,
        rejected=report.rejected,
        new_statuses=len(report.new_statuses),
    )
    return PublishSummary(published=report.row_count, report=report)
