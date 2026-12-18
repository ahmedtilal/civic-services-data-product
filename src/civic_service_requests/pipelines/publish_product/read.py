from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

from civic_service_requests.intermediate_store import IntermediateStore
from civic_service_requests.pipelines.publish_product.context import PublishProductContext
from civic_service_requests.product_store import ProductStore


@dataclass(frozen=True)
class IntermediateBatch:
    rows: pl.DataFrame
    rejected: int
    known_statuses: frozenset[str]


def make_read_intermediate_window(
    intermediate: IntermediateStore, products: ProductStore
) -> Callable[[PublishProductContext], IntermediateBatch]:
    def read_intermediate_window(context: PublishProductContext) -> IntermediateBatch:
        staged = intermediate.read_window(context.window_start, context.window_end)
        return IntermediateBatch(
            rows=staged.rows,
            rejected=staged.rejected,
            known_statuses=frozenset(products.published_statuses()),
        )

    return read_intermediate_window
