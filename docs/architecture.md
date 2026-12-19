# Architecture

## Product scope

Civic Service Requests is one domain data product in a learning project. It publishes documented NYC 311 data for analysis by request date, agency, problem category, borough, and location.

The project demonstrates product boundaries, contracts, and quality expectations on a single source. It does not claim to model independent teams or prove organizational data mesh governance.

## Data flow

```mermaid
flowchart LR
  SRC[NYC Open Data 311 CSV] --> RAW[Input port: unchanged raw files and manifest]
  RAW --> VALIDATE[Validate and normalize]
  VALIDATE --> INT[Intermediate intermediate schema]
  INT --> OUT[Published output port]
  OUT --> USER[Analyst or another product]
```

- **Input port:** a bounded CSV extract from NYC Open Data. Later work can add other source formats.
- **Raw layer:** unchanged CSV pages and a manifest. The manifest records the source, requested window, retrieval time, counts, sizes, and checksums. It marks the run complete only after all pages are written.
- **Intermediate layer:** validated and normalized records in a private `intermediate` schema. Its table layout can change as the pipeline learns more about the source. `civic-data build-intermediate` replaces one interval of `intermediate.service_requests` from the latest complete raw run in a single transaction and records rejected rows in `intermediate.rejects` ([ADR 0002](adr/0002-intermediate-overwrites-the-interval.md)).
- **Output port:** the documented contract in the `odp` schema. Consumers depend on this interface rather than raw files or intermediate tables. `civic-data publish-product` runs the quality gate on one interval of intermediate and, only if it passes, replaces that interval in a snapshot table in one transaction. The view `odp.civic_service_requests` selects the ten contract columns from the snapshot, so a later intermediate rebuild is not visible to consumers until it is published ([ADR 0003](adr/0003-publish-a-gated-snapshot.md)).

The draft schema and quality expectations live in [the data product contract](data-product.md) and machine-readable [product.yaml](../product.yaml).

## Local first

The first version runs on a laptop: raw pages are files on disk, and the intermediate table and output view live in one DuckDB file. A cloud account is not required: the local backend is the default, and part 6 adds Google Cloud as a second backend.

Cloud access sits behind small interfaces, such as a raw store with read and write operations for pages and manifests. Part 6 adds Cloud Storage and BigQuery implementations (`--backend gcp`) without changing the pipeline steps or the product fields. Pure transformations and `--help` never need credentials.

Cloud shape (part 6): one project, with Cloud Storage and BigQuery co-located in `europe-west2`. The raw bucket holds the input port. BigQuery has three datasets named after the ports ([ADR 0004](adr/0004-name-the-schemas-after-the-ports.md)): `civic_services_intermediate`, `civic_services_odp` (the snapshot and the consumer view) and `civic_services_audit` (quality reports). A runtime service account can create and read raw objects but not overwrite or delete them, edits only those datasets, and has no key. [Terraform](../infra/README.md) creates all of it, with its state in a remote bucket. Interval replaces run as BigQuery transactions ([ADR 0005](adr/0005-replace-intervals-in-bigquery-with-a-transaction.md)).

## Runtime

One installable Python package exposes the `civic-data` Typer CLI. Command options are validated at the boundary with Pydantic. Masoora wires the internal steps in process; it is not durable storage, a scheduler, or a persistent catalog.

The planned pipeline commands are:

1. `land-raw` fetches the bounded source batch and writes original pages plus a manifest.
2. `build-intermediate` reads a completed raw run, validates and normalizes it, and merges intermediate data.
3. `publish-product` checks quality for one interval and replaces that interval of the consumer-facing output.
4. `run-daily` calls the three pipelines in process over a rolling window and stops at the first failure. A Cloud Run Job runs it on a Cloud Scheduler trigger ([operations](operations.md), [ADR 0007](adr/0007-run-daily-rolls-a-window.md)).

## Reliability boundaries

- Each run receives a unique run ID (a UTC timestamp plus a short random suffix, so listings sort by time) and preserves its source input for replay. See [ADR 0001](adr/0001-run-completeness-and-reconciliation.md).
- Downstream stages read only runs that have a completion manifest, and take the latest complete run for a batch.
- A page request that fails stops the run by default. `--retries` sets a bounded number of retries per page; a run that exhausts them stays incomplete, and its pages are kept.
- Paging is not locked. Rows can be skipped or repeated at page boundaries while the live source changes. The manifest counts repeated `unique_key` values and records the source's own count as an observation; a later run of the same batch catches skipped rows.
- Writes must be safe to retry; a rerun of the same batch must not duplicate output.
- The NYC source may revise older records. A created-date window is a bounded batch, not a complete incremental-change strategy.
- No freshness SLA is published until update behavior and scheduled runs have been measured.
