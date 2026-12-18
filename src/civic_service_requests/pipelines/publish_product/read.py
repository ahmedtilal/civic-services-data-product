from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.product_store import ProductStore
from civic_service_requests.staging_store import StagingStore


@dataclass(frozen=True)
class StagedBatch:
    rows: pl.DataFrame
    rejected: int
    known_statuses: frozenset[str]


def make_read_staged_window(
    staging: StagingStore, products: ProductStore
) -> Callable[[PublishProductContext], StagedBatch]:
    def read_staged_window(context: PublishProductContext) -> StagedBatch:
        staged = staging.read_window(context.window_start, context.window_end)
        return StagedBatch(
            rows=staged.rows,
            rejected=staged.rejected,
            known_statuses=frozenset(products.published_statuses()),
        )

    return read_staged_window
