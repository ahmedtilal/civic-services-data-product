from datetime import UTC, date, datetime

import pytest

from civic_service_requests.gcs_raw_store import GcsRawStore
from civic_service_requests.manifest import MANIFEST_NAME, Manifest


class FakeObjects:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}

    def put(self, path: str, data: bytes) -> None:
        self.data[path] = data

    def get(self, path: str) -> bytes | None:
        return self.data.get(path)

    def run_ids(self) -> list[str]:
        return sorted({path.split("/", 1)[0] for path in self.data})


@pytest.fixture
def objects() -> FakeObjects:
    return FakeObjects()


@pytest.fixture
def store(objects) -> GcsRawStore:
    return GcsRawStore(objects)


def manifest(run_id: str) -> Manifest:
    return Manifest(
        run_id=run_id,
        source_url="https://fake.example/311.csv",
        window_start=date(2025, 1, 1),
        window_end=date(2025, 1, 8),
        page_size=2,
        retrieved_at=datetime(2025, 2, 1, tzinfo=UTC),
        pages=[],
        total_rows=0,
        total_bytes=0,
        source_count=None,
        duplicate_unique_keys=0,
    )


def test_pages_are_kept_byte_for_byte_at_a_path_relative_to_the_raw_root(store, objects):
    page = 'unique_key,descriptor\r\n1,"Café,\nnoise"\r\n'.encode()

    path = store.write_page("run-1", "page-00000.csv", page)

    assert path == "run-1/page-00000.csv"
    assert store.read_page(path) == page


def test_a_run_without_a_manifest_is_listed_but_incomplete(store):
    store.write_page("run-1", "page-00000.csv", b"unique_key\n1\n")

    assert store.list_runs() == ["run-1"]
    assert store.read_manifest("run-1") is None


def test_a_written_manifest_makes_the_run_complete_and_round_trips(store, objects):
    store.write_manifest(manifest("run-1"))

    assert f"run-1/{MANIFEST_NAME}" in objects.data
    assert store.read_manifest("run-1") == manifest("run-1")


def test_reading_a_missing_page_fails_loudly(store):
    with pytest.raises(FileNotFoundError):
        store.read_page("run-1/page-00000.csv")
