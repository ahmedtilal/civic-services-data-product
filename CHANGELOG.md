# Changelog

All notable changes to the `civic-data` CLI are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

A version bump in `pyproject.toml` is what publishes a release: the container image is tagged with the version, and the entry below becomes the release notes. See [Releasing](docs/development.md#releasing).

## [Unreleased]

## [0.2.1] - 2026-12-20

### Added

- Configurable per page retries for `run-daily` with `--retries` or `CIVIC_RETRIES`, and a Terraform setting for the Cloud Run job.

## [0.2.0] - 2026-12-19

### Added

- `run-daily`: land, build and publish a rolling window ending before today (New York), stopping at the first failing stage.
- Structured JSON logs when `CIVIC_LOG_FORMAT=json`, with run ID, bounds, outcome, counts and duration for every stage.
- A Cloud Run Job and a Cloud Scheduler trigger in Terraform.

## [0.1.0] - 2026-12-19

### Added

- `land-raw`: land one batch of NYC 311 source pages and a manifest.
- `build-intermediate`: validate and normalize one interval, with rejects reported.
- `publish-product`: check one interval against the quality gate and publish it behind the output port view.
- `--backend gcp` on the three commands: Cloud Storage for raw files, BigQuery for the intermediate layer, the output port and quality reports. Local files and DuckDB remain the default.
- A Dockerfile for the CLI image.
