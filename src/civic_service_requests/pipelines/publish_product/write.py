import logging
from collections.abc import Callable

from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.pipelines.publish_product.read import IntermediateBatch
from civic_service_requests.product_store import FAILED, PUBLISHED, ProductStore
from civic_service_requests.quality_report import QualityReport

logger = logging.getLogger(__name__)


class QualityCheckFailed(Exception):
    def __init__(self, report: QualityReport) -> None:
        super().__init__(f"quality checks failed: {report.failures}")
        self.report = report


def make_publish_window(
    products: ProductStore,
) -> Callable[[PublishProductContext, IntermediateBatch, QualityReport], None]:
    def publish_window(
        context: PublishProductContext, batch: IntermediateBatch, report: QualityReport
    ) -> None:
        def record(outcome: str) -> None:
            products.record_report(
                context.window_start,
                context.window_end,
                publish_run_id=context.run_id,
                outcome=outcome,
                report=report,
            )

        if not report.passed:
            record(FAILED)
            raise QualityCheckFailed(report)
        result = products.replace_window(
            context.window_start,
            context.window_end,
            publish_run_id=context.run_id,
            rows=batch.rows,
        )
        record(PUBLISHED)
        logger.info(
            "run_id=%s deleted=%d inserted=%d", context.run_id, result.deleted, result.inserted
        )

    return publish_window
