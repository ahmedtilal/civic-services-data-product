"""The Google Cloud stores. Cloud libraries load inside the functions, so the CLI's help and the
local backend need neither the libraries' start-up cost nor credentials."""

from civic_service_requests.intermediate_store import IntermediateStore
from civic_service_requests.product_store import ProductStore
from civic_service_requests.raw_store import RawStore

DEFAULT_LOCATION = "europe-west2"


def gcp_raw_store(project: str | None, bucket: str) -> RawStore:
    from google.cloud import storage

    from civic_service_requests.gcs_raw_store import GcsObjects, GcsRawStore

    return GcsRawStore(GcsObjects(storage.Client(project=project), bucket))


def gcp_intermediate_store(project: str, location: str = DEFAULT_LOCATION) -> IntermediateStore:
    from civic_service_requests.bigquery_intermediate_store import BigQueryIntermediateStore
    from civic_service_requests.warehouse import BigQueryWarehouse

    return BigQueryIntermediateStore(BigQueryWarehouse(project, location))


def gcp_product_store(project: str, location: str = DEFAULT_LOCATION) -> ProductStore:
    from civic_service_requests.bigquery_product_store import BigQueryProductStore
    from civic_service_requests.warehouse import BigQueryWarehouse

    return BigQueryProductStore(BigQueryWarehouse(project, location))
