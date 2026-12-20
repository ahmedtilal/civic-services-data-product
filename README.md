# Civic Service Requests

A small, replayable NYC 311 data product built as the project for the **Build a Data Platform on a Budget** series.

The project is local first. It starts with the product boundary, a versioned Python package, and its command-line entry point, then adds the pipeline in stages: source profiling, raw landing, refinement, a local output port, a Google Cloud deployment, and operations.

## Branches

Each part of the series is a branch. A branch is the previous branch plus one commit, so the diff between neighbouring branches is the change its article describes. See the [series roadmap](docs/roadmap.md) for the full list.

You are on `part-07-schedule-observe`, which covers article 8.

## Quick start

Install [uv](https://docs.astral.sh/uv/) 0.13.1 or later in the 0.13 series, then install the project’s Python 3.14 interpreter and locked dependencies:

```sh
uv python install 3.14
make sync
make run
```

The initial CLI exposes:

```sh
uv run --locked civic-data about
uv run --locked civic-data version
uv run --locked civic-data land-raw --help
```

## Land a raw batch

`land-raw` fetches one batch (a created-date window) as ordered CSV pages and keeps them byte-for-byte under `data/raw/<run-id>/`. It writes `manifest.json` last; a run without a manifest is incomplete and ignored downstream. With no options it lands the tutorial window, 1–7 January 2025, in pages of 10,000 rows:

```sh
uv run --locked civic-data land-raw
uv run --locked civic-data land-raw --start 2025-01-01 --end 2025-01-03 --retries 2
```

`--end` is exclusive. Rerunning a batch creates a new run and never overwrites an earlier one. The live source can change while paging, so a run is not a transactional snapshot; see [ADR 0001](docs/adr/0001-run-completeness-and-reconciliation.md).

## Build the intermediate layer

`build-intermediate` reads the latest complete run for one interval, checks each page against its manifest, validates and normalizes the rows, and replaces that interval in the `intermediate` schema of `data/civic.duckdb` in one transaction. Rows that fail validation are listed in `intermediate.rejects`. Run it with the same `--start` and `--end` as `land-raw`; a scheduler passes its data interval here:

```sh
uv run --locked civic-data build-intermediate
uv run --locked civic-data build-intermediate --start 2025-01-01 --end 2025-01-03
```

Rebuilding an interval gives the same rows, and a newer landing replaces them, including removing requests the source no longer returns. See [ADR 0002](docs/adr/0002-intermediate-overwrites-the-interval.md).

## Publish the output port

`publish-product` checks one interval of intermediate against the quality gate and, if it passes, replaces that interval in the published snapshot behind the view `odp.civic_service_requests`. Consumers query that view and never touch `intermediate` or the raw files. Run it with the same `--start` and `--end` as `build-intermediate`:

```sh
uv run --locked civic-data publish-product
uv run --locked civic-data publish-product --start 2025-01-01 --end 2025-01-03
```

The gate fails on an empty interval, a missing `request_id` or `created_at`, a repeated `request_id`, and coordinates outside the globe. It reports null rates, rejects, and new status values without failing. A failed gate exits 1 and leaves the published data as it was. See [ADR 0003](docs/adr/0003-publish-a-gated-snapshot.md).

A consumer needs the database file, opened read-only. For example, [queries/requests_by_month_and_borough.sql](queries/requests_by_month_and_borough.sql) counts requests by month and borough:

```python
import duckdb

with duckdb.connect("data/civic.duckdb", read_only=True) as con:
    con.sql(open("queries/requests_by_month_and_borough.sql").read()).show()
```

## Deploy to Google Cloud

The same three commands run against Google Cloud with `--backend gcp`: raw pages and manifests go to a Cloud Storage bucket, and the intermediate layer, the output port and the quality reports are BigQuery datasets in `europe-west2`. The local backend stays the default.

```sh
export CIVIC_GCP_PROJECT=your-project-id
export CIVIC_RAW_BUCKET=your-project-id-civic-raw
uv run --locked civic-data land-raw --backend gcp --end 2025-01-03
uv run --locked civic-data build-intermediate --backend gcp --end 2025-01-03
uv run --locked civic-data publish-product --backend gcp --end 2025-01-03
```

The commands use your Application Default Credentials (`gcloud auth application-default login`); no key file is needed. [infra/README.md](infra/README.md) creates the project resources with Terraform, from a remote state bucket you create once, and explains the service account. Build the CLI image with `docker build -t civic-data .`. No project ID, key or Terraform state is committed. See [ADR 0005](docs/adr/0005-replace-intervals-in-bigquery-with-a-transaction.md).

Infrastructure changes are planned in pull requests and applied by GitHub Actions after approval, and the CLI image is pushed to Artifact Registry, tagged with the version, when the version in `pyproject.toml` is bumped. See [Releasing](docs/development.md#releasing) and [CHANGELOG.md](CHANGELOG.md).

Use `make check` to run Ruff lint and formatting checks, Pyrefly type checks, and the tests. See [Development](docs/development.md) for the full workflow.

## Schedule and observe

`civic-data run-daily` lands, builds and publishes one rolling window in a single process, stopping at the first failing stage:

```sh
uv run --locked civic-data run-daily --as-of 2025-01-05 --lookback-days 3
uv run --locked civic-data run-daily --as-of 2025-01-05 --retries 1
```

`--retries` sets the number of retries for a failed source page, from `0` through `10`, and defaults to `0`. `CIVIC_RETRIES` sets the same value; an explicit `--retries` takes precedence. Values outside that range fail before a source request. Terraform sets the Cloud Run job's value with `daily_retries`.

On Google Cloud, a Cloud Scheduler trigger starts the Cloud Run Job `civic-data-daily` once a day (Terraform in `infra/`). Each stage logs its run ID, bounds, outcome, counts and duration, as JSON when `CIVIC_LOG_FORMAT=json`, and never row content. The default lookback and the schedule are unmeasured placeholders, there are no alerts yet, and no freshness SLA is published. [docs/operations.md](docs/operations.md) covers reading a run and recovering a failed one; see also [ADR 0007](docs/adr/0007-run-daily-rolls-a-window.md).

## Project documentation

- [Architecture](docs/architecture.md) — boundaries, layers, and runtime shape.
- [Data product contract](docs/data-product.md) — source, proposed schema, quality rules, and limitations.
- [Development](docs/development.md) — uv, Ruff, and Make commands.
- [Series roadmap](docs/roadmap.md) — the branch for each installment.
- [Project agent instructions](AGENTS.md) — implementation and documentation rules.

## Project layout

```text
.
├── docs/
├── notebooks/
├── src/civic_service_requests/
├── tests/
├── product.yaml
├── Makefile
└── pyproject.toml
```

## Data source

The product uses NYC Open Data’s [311 Service Requests dataset](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9). The first bounded tutorial window is 1–7 January 2025. Its measured row count and extract size are in the [data product contract](docs/data-product.md#observed-source-measurements). To explore the source yourself, open the notebook:

```sh
uvx marimo edit --sandbox notebooks/nyc_311_exploration.py
```

The notebook only reads from the source and writes nothing. No cloud project ID, billing account, credentials, or source extract is included in this branch.
