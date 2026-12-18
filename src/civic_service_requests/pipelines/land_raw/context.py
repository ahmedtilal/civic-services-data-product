from pydantic import Field

from civic_service_requests.batch import BatchContext

DEFAULT_PAGE_SIZE = 10_000
DEFAULT_RETRIES = 0


class LandRawContext(BatchContext):
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, gt=0)
    retries: int = Field(default=DEFAULT_RETRIES, ge=0, le=10, description="Retries per page.")
    retry_delay_seconds: float = Field(default=1.0, ge=0)
