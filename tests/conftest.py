from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from civic_service_requests.pipelines.land_raw import LandRawContext
from civic_service_requests.raw_store import LocalRawStore

HEADER = "unique_key,created_date,descriptor"


class FakeSource:
    source_url = "https://fake.example/311.csv"

    def __init__(
        self, keys: list[int], fail_pages: dict[int, int] | None = None, count_fails: bool = False
    ) -> None:
        # A quoted newline and non-ASCII text check that bytes are kept as received.
        self.rows = [f'{key},2025-01-02T00:00:00,"Noise,\nCafé {key}"' for key in keys]
        self.fail_pages = dict(fail_pages or {})  # page index -> failures still to raise
        self.count_fails = count_fails
        self.requests: list[int] = []
        self.served: dict[int, bytes] = {}

    def count(self, start: date, end: date) -> int:
        if self.count_fails:
            raise ConnectionError("boom")
        return len(self.rows)

    def fetch_page(self, start: date, end: date, offset: int, limit: int) -> bytes:
        self.requests.append(offset)
        index = offset // limit
        if self.fail_pages.get(index, 0) > 0:
            self.fail_pages[index] -= 1
            raise ConnectionError("boom")
        data = ("\n".join([HEADER, *self.rows[offset : offset + limit]]) + "\n").encode()
        self.served[offset] = data
        return data

    def close(self) -> None:
        pass


@pytest.fixture
def make_source() -> type[FakeSource]:
    return FakeSource


@pytest.fixture
def make_context() -> Callable[..., LandRawContext]:
    def make(**overrides: Any) -> LandRawContext:
        options: dict[str, Any] = {"page_size": 2, "retry_delay_seconds": 0, **overrides}
        return LandRawContext(**options)

    return make


@pytest.fixture
def store(tmp_path) -> LocalRawStore:
    return LocalRawStore(tmp_path / "raw")


class FakeWarehouse:
    """Records what the BigQuery stores ask of the warehouse, in order, and plays back results."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, Any]] = []
        self.results: dict[str, list[dict[str, Any]]] = {}  # SQL marker -> rows returned
        self.failures: dict[str, Exception] = {}  # SQL marker -> error raised

    def run(self, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        self.events.append(("run", sql, dict(params or {})))
        for marker, error in self.failures.items():
            if marker in sql:
                raise error
        for marker, rows in self.results.items():
            if marker in sql:
                return rows
        return []

    def load_parquet(self, table: str, path: Path) -> None:
        # The file is a temporary one, so keep what it held.
        self.events.append(("load", table, pl.read_parquet(path)))

    def runs(self) -> list[tuple[str, dict[str, Any]]]:
        return [(sql, params) for kind, sql, params in self.events if kind == "run"]

    def loads(self) -> dict[str, pl.DataFrame]:
        return {table: frame for kind, table, frame in self.events if kind == "load"}


@pytest.fixture
def warehouse() -> FakeWarehouse:
    return FakeWarehouse()
