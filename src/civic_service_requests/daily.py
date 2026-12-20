from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from masoora import StepExecutionError
from pydantic import BaseModel, Field

from civic_service_requests.intermediate_store import IntermediateStore
from civic_service_requests.manifest import Manifest
from civic_service_requests.pipelines import build_intermediate, land_raw, publish_product
from civic_service_requests.pipelines.land_raw.context import DEFAULT_RETRIES
from civic_service_requests.product_store import ProductStore
from civic_service_requests.raw_store import RawStore
from civic_service_requests.source import RawSource

# The source's created dates are New York dates.
SOURCE_TIMEZONE = ZoneInfo("America/New_York")

# Unmeasured placeholder until the source's revision lag has been measured.
DEFAULT_LOOKBACK_DAYS = 3


class DailyOptions(BaseModel):
    as_of: date = Field(description="Today; the window ends before it.")
    lookback_days: int = Field(
        default=DEFAULT_LOOKBACK_DAYS,
        ge=1,
        description="Days before as_of to land, build and publish again.",
    )
    retries: int = Field(
        default=DEFAULT_RETRIES,
        ge=0,
        le=10,
        description="Retries per source page before landing stops.",
    )


class DailyRunFailed(Exception):
    """A stage stopped, so the later stages did not run. `__cause__` is its StepExecutionError."""

    def __init__(self, stage: str, original: BaseException) -> None:
        self.detail = f"{type(original).__name__}: {original}"
        super().__init__(f"{stage} failed: {self.detail}")
        self.stage = stage


@dataclass(frozen=True)
class DailySummary:
    window_start: date
    window_end: date
    landed: Manifest
    built: build_intermediate.BuildSummary
    published: publish_product.PublishSummary


def source_today(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(SOURCE_TIMEZONE).date()


def daily_window(as_of: date, lookback_days: int) -> tuple[date, date]:
    return as_of - timedelta(days=lookback_days), as_of


def run_daily(
    *,
    as_of: date,
    lookback_days: int,
    retries: int = DEFAULT_RETRIES,
    source: RawSource,
    raw: RawStore,
    intermediate: IntermediateStore,
    products: ProductStore,
) -> DailySummary:
    start, end = daily_window(as_of, lookback_days)
    try:
        landed = land_raw.run(
            land_raw.LandRawContext(window_start=start, window_end=end, retries=retries),
            source,
            raw,
        )
    except StepExecutionError as exc:
        raise DailyRunFailed(land_raw.STAGE, exc.original) from exc
    try:
        built = build_intermediate.run(
            build_intermediate.BuildIntermediateContext(window_start=start, window_end=end),
            raw,
            intermediate,
        )
    except StepExecutionError as exc:
        raise DailyRunFailed(build_intermediate.STAGE, exc.original) from exc
    try:
        published = publish_product.run(
            publish_product.PublishProductContext(window_start=start, window_end=end),
            intermediate,
            products,
        )
    except StepExecutionError as exc:
        raise DailyRunFailed(publish_product.STAGE, exc.original) from exc
    return DailySummary(start, end, landed, built, published)
