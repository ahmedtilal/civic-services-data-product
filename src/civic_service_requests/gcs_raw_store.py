from typing import Protocol

from google.cloud import storage

from civic_service_requests.manifest import MANIFEST_NAME, Manifest


class ObjectStorage(Protocol):
    def put(self, path: str, data: bytes) -> None:
        """An object appears whole or not at all."""
        ...

    def get(self, path: str) -> bytes | None: ...

    def run_ids(self) -> list[str]:
        """The first path segment of every object, sorted and without repeats."""
        ...


class GcsObjects:
    def __init__(self, client: storage.Client, bucket: str) -> None:
        self.client = client
        self.bucket = client.bucket(bucket)

    def put(self, path: str, data: bytes) -> None:
        self.bucket.blob(path).upload_from_string(data, content_type="application/octet-stream")

    def get(self, path: str) -> bytes | None:
        blob = self.bucket.blob(path)
        if not blob.exists():
            return None
        return blob.download_as_bytes()

    def run_ids(self) -> list[str]:
        # A run holds a handful of objects, so listing names beats relying on delimiter prefixes,
        # which the client attaches to the iterator only at runtime.
        blobs = self.client.list_blobs(self.bucket, fields="items(name),nextPageToken")
        return sorted({blob.name.split("/", 1)[0] for blob in blobs})


class GcsRawStore:
    """A bucket is the raw root. A GCS object is written whole, so no temporary file is needed."""

    def __init__(self, objects: ObjectStorage) -> None:
        self.objects = objects

    def write_page(self, run_id: str, name: str, data: bytes) -> str:
        relative = f"{run_id}/{name}"
        self.objects.put(relative, data)
        return relative

    def write_manifest(self, manifest: Manifest) -> None:
        payload = manifest.model_dump_json(indent=2).encode()
        self.objects.put(f"{manifest.run_id}/{MANIFEST_NAME}", payload)

    def read_page(self, path: str) -> bytes:
        data = self.objects.get(path)
        if data is None:
            raise FileNotFoundError(path)
        return data

    def read_manifest(self, run_id: str) -> Manifest | None:
        data = self.objects.get(f"{run_id}/{MANIFEST_NAME}")
        return None if data is None else Manifest.model_validate_json(data)

    def list_runs(self) -> list[str]:
        return self.objects.run_ids()
