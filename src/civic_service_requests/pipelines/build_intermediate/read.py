import hashlib
from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

from civic_service_requests.manifest import PageRecord
from civic_service_requests.pipelines.build_intermediate.context import BuildIntermediateContext
from civic_service_requests.raw_store import RawStore, latest_complete_run


class NoCompleteRun(Exception):
    """The raw store has no complete run for the requested window."""


class PageIntegrityError(Exception):
    """A stored page no longer matches the manifest that describes it."""


@dataclass(frozen=True)
class RawPage:
    path: str
    frame: pl.DataFrame


@dataclass(frozen=True)
class RawRun:
    run_id: str
    pages: list[RawPage]


def _read_verified(store: RawStore, record: PageRecord) -> RawPage:
    data = store.read_page(record.path)
    if len(data) != record.bytes or hashlib.sha256(data).hexdigest() != record.sha256:
        raise PageIntegrityError(f"{record.path} does not match its manifest")
    frame = pl.read_csv(data, infer_schema=False, raise_if_empty=False)
    return RawPage(path=record.path, frame=frame)


def make_read_latest_run(store: RawStore) -> Callable[[BuildIntermediateContext], RawRun]:
    def read_latest_run(context: BuildIntermediateContext) -> RawRun:
        manifest = latest_complete_run(store, context.window_start, context.window_end)
        if manifest is None:
            raise NoCompleteRun(f"no complete run for {context.window_start}..{context.window_end}")
        return RawRun(
            run_id=manifest.run_id,
            pages=[_read_verified(store, record) for record in manifest.pages],
        )

    return read_latest_run
