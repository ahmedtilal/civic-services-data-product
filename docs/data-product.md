# Data Product Contract

This is a draft contract for product `civic_service_requests`. The authoritative machine-readable draft is [product.yaml](../product.yaml). Confirm field parsing, null behavior, and proposed names against a captured source extract before publishing a stable table.

## Purpose and consumer

The product supports analysis of NYC service requests over time and by responding agency, problem category, borough, and location. Consumers query the published output (`odp.civic_service_requests`); they do not depend on raw files or intermediate tables.

## Source and batch

- **Source:** NYC Open Data, [311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9), dataset `erm2-nwe9`.
- **CSV endpoint:** `https://data.cityofnewyork.us/resource/erm2-nwe9.csv`.
- **Tutorial window:** `created_date >= 2025-01-01T00:00:00` and `created_date < 2025-01-08T00:00:00`. The size of this window was measured once in part 2; see [Observed source measurements](#observed-source-measurements). The source can change, so a later run may differ.
- The source is updated daily and may change historical values. A run records the request bounds and retrieval time; the result is the set of responses received, not a transactionally consistent source snapshot.

See NYC's [dataset update notes](https://www.nyc.gov/opendata/news/all-news/311-Service-Requests-Updates) and [column metadata](https://data.cityofnewyork.us/api/views/erm2-nwe9/columns.json).

## Observed source measurements

Measured from the live source with [the exploration notebook](../notebooks/nyc_311_exploration.py) on 21 November 2026 (about 13:15 UTC). These are point-in-time observations for the 1–7 January 2025 window, not guarantees.

| Observation | Value |
|---|---|
| Rows with `created_date` in the window | 90,575 (count query), 90,575 (rows downloaded) |
| CSV pages at 10,000 rows per page | 10 |
| CSV bytes downloaded for the window | 65,098,424 (about 65.1 MB) |
| Size estimated from the sample before downloading | about 64 MB |
| Distinct `unique_key` values in the window | 90,575, so no duplicates in this download |
| Rows with an empty `created_date` in the window | 0 |

The sample was 200 rows from each of the 7 days, ordered by `created_date` and `unique_key` (1,400 rows, 44 columns, all ten fields in the draft contract present):

- `latitude` and `longitude` were empty in about 0.2% of sampled rows. The other contract fields had no empty values in the sample.
- The sample had 59 distinct `complaint_type` values, five borough values, and only two `status` values (`Closed`, `Unspecified`).

The sample is the earliest rows of each day, so it is not representative. Do not infer null rates or the full set of statuses from it. The contract still allows a null `closed_at`, `latitude`, and `longitude`, and treats `status` and category values as open-ended. Null rates and uniqueness over a landed batch are checked by the pipeline in later parts.

## Ports and storage

The default implementation is local. With `--backend gcp`, part 6 maps the same layers to Cloud Storage and BigQuery in `europe-west2`: raw pages and manifests in a bucket, `civic_services_intermediate`, `civic_services_odp` (consumers query the view `civic_services_odp.civic_service_requests`) and `civic_services_audit`. The ten product fields and the quality gate are the same. BigQuery stores `created_at` and `closed_at` as `DATETIME`, like the local naive timestamps.

- Raw pages are kept byte-for-byte under `data/raw/<run-id>/`.
- `manifest.json` records source URL, date bounds, run ID, retrieval time, page offsets, row counts, sizes, and SHA-256 checksums. Page paths are relative to the raw root. It is written last and marks a complete run.
- Intermediate records remain in the `intermediate` schema of the local DuckDB file (`data/civic.duckdb` by default); table names and internal schema are implementation details. `build-intermediate` overwrites one interval at a time. Rows without a `unique_key` or with an unparseable `created_date` are not loaded; they are listed in `intermediate.rejects` by page path and row number, with no source payload.
- The consumer output is the view `odp.civic_service_requests`, which selects the fields below from the published snapshot table `odp.service_requests_published`. `publish-product` replaces one interval of the snapshot at a time, and only after the quality gate passes ([ADR 0003](adr/0003-publish-a-gated-snapshot.md)). The proposed output fields are below.

## Proposed output schema

| Field | DuckDB type | Source field | Contract |
|---|---|---|---|
| `request_id` | VARCHAR | `unique_key` | Required and unique per service request |
| `created_at` | TIMESTAMP | `created_date` | Required; source has no timezone |
| `closed_at` | TIMESTAMP | `closed_date` | Nullable; source has no timezone |
| `agency_code` | VARCHAR | `agency` | Nullable responding agency acronym |
| `problem_category` | VARCHAR | `complaint_type` | Nullable |
| `problem_detail` | VARCHAR | `descriptor` | Nullable |
| `status` | VARCHAR | `status` | Nullable; new values are observed, not rejected |
| `borough` | VARCHAR | `borough` | Nullable |
| `latitude` | DOUBLE | `latitude` | Nullable |
| `longitude` | DOUBLE | `longitude` | Nullable |

The normalized output names and types are proposals. Verify them against the selected extract before treating this table as stable. The product fields stay the same when the backend changes in part 6.

## Quality gate

`publish-product` checks one interval of intermediate before publishing it.

| Check | Effect |
|---|---|
| The interval has no rows | Fails |
| A row has no `request_id` or no `created_at` | Fails |
| A `request_id` appears more than once | Fails |
| `latitude` is outside -90..90 or `longitude` outside -180..180 | Fails |
| Row count, null rate of `closed_at`, `latitude` and `longitude`, rejects recorded for the interval | Reported |
| A `status` value not yet in the published snapshot | Reported for review, never rejected |

Every attempt, passed or failed, is kept as one row in `audit.quality_reports` (run ID, interval, outcome, time, row count, rejects, failures, null rates, and new statuses), so the history can be audited. The table is outside the consumer contract and is only added to.

A failed check reports how many rows broke a rule, never the rows. There is no minimum row count: any threshold would be an invented number, so compare the reported count with earlier runs. A consumer example is [queries/requests_by_month_and_borough.sql](../queries/requests_by_month_and_borough.sql). It counts published requests; it does not measure civic need or agency performance.

## Quality expectations

- Reject or quarantine rows without `unique_key` or with an unparseable `created_date`.
- Enforce uniqueness of `request_id`; rerunning the same batch must not duplicate output.
- Allow nullable closing dates and coordinates; report their null rates.
- Treat status and category values as open-ended and surface new values for review.
- Record product ID, run ID, requested bounds, extracted/accepted/rejected counts, duration, and outcome.
- Keep source payloads and credentials out of routine logs.
- Do not set a freshness SLA until source corrections and schedule behavior have been measured.
