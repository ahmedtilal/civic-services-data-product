# Project Instructions

## Purpose and source of truth

This repository implements the Civic Service Requests data product for the **Build a Data Platform on a Budget** series. Read the workspace [AGENTS.md](../../AGENTS.md) and [NYC 311 product architecture](../../docs/data-products/nyc-311-civic-services-v1.md) before changing architecture or data contracts.

Use the full product ID `civic_service_requests`. The first source is the NYC Open Data 311 dataset `erm2-nwe9`. This is one domain product and a learning project; do not claim that it demonstrates independent mesh teams or organization-wide data mesh governance.

## Branches and this file

Each part of the series is a branch, and a branch is the previous one plus one squashed commit. See [the roadmap](docs/roadmap.md) for the list. This file describes the branch it is on: update it in the same commit that changes what the branch contains, and do not describe code or infrastructure that a later branch adds.

**Current branch: `part-07-schedule-observe` (article 8).** It adds `civic-data run-daily`, a Cloud Run Job and Cloud Scheduler trigger in `infra/modules/job`, and structured run logs ([ADR 0007](docs/adr/0007-run-daily-rolls-a-window.md), [operations](docs/operations.md)). Part 6 added a Google Cloud backend behind the same store interfaces: `--backend gcp` on `land-raw`, `build-intermediate` and `publish-product` uses a Cloud Storage raw bucket and BigQuery datasets in `europe-west2` ([ADR 0005](docs/adr/0005-replace-intervals-in-bigquery-with-a-transaction.md)), `infra/` holds the Terraform, the `Dockerfile` builds the CLI image, and GitHub Actions plans and applies the Terraform and publishes a version-tagged image when the version is bumped. Local files and DuckDB stay the default. It builds on `civic-data publish-product` ([ADR 0003](docs/adr/0003-publish-a-gated-snapshot.md)), `build-intermediate` ([ADR 0002](docs/adr/0002-intermediate-overwrites-the-interval.md)) and `land-raw` ([ADR 0001](docs/adr/0001-run-completeness-and-reconciliation.md)).

- The exploration notebook (`notebooks/nyc_311_exploration.py`) still declares its own pinned dependencies and writes nothing.
- Record measured source numbers with the date and a note that they are point-in-time. Never record an estimate as a measurement. Tests must not depend on live source numbers.

### Masoora and run contexts

- Masoora wires steps in process only. It is not storage, a scheduler, or a catalog.
- Each pipeline has a Pydantic `PipelineContext` subclass that validates options (window bounds, page size, retries) before any request. The Typer CLI only builds the context, calls the pipeline's `run`, and unwraps `StepExecutionError` into a clear message and exit code.
- Build pipelines with a factory that takes the source and store (`build_pipeline(source, store)`), so tests inject fakes.

### Raw store, landing, and manifest rules

- Storage sits behind the `RawStore` interface; `LocalRawStore` writes `data/raw/<run-id>/` and `GcsRawStore` writes `<run-id>/` in the raw bucket. Manifest page paths are relative to the raw root.
- Keep pages byte-for-byte as received. Never rewrite, reformat, or delete a page.
- Write the manifest last and atomically. Its presence is the only thing that makes a run complete; incomplete runs are kept and ignored, never cleaned up or resumed.
- Reruns create a new run ID and new files; never overwrite an earlier run. Downstream reads the latest complete run for a batch.
- Retries default to 0. The source count is recorded, not enforced. Paging is not locked, so skipped rows are possible; only repeated `unique_key` values are counted.
- Tests need no network. Their layout and scope are in [the coding standards](CODING_STANDARDS.md#tests).
- Logs carry run ID, bounds, counts, duration, and outcome only.

### Intermediate layer and intermediate rules

- `build-intermediate` takes the interval a scheduler passes (`--start`, exclusive `--end`) and reads only the latest complete run whose window equals it. With none, it fails; it never reads another window or an incomplete run.
- Verify every page's size and SHA-256 against the manifest before parsing. Never modify raw files.
- Intermediate writes go through the `IntermediateStore` interface (`DuckDbIntermediateStore` locally). One transaction deletes the interval's rows, inserts the new ones, and replaces the interval's rows in `intermediate.rejects`; a failure leaves the earlier rows. `request_id` stays unique.
- Rejects hold the page path, row number, `unique_key`, and reason, never the row payload.
- Tests use a real DuckDB file in a temporary directory.

### Quality gate and output port rules

- Consumers read only the `odp.civic_service_requests` view. Publishing goes through the `ProductStore` interface (`DuckDbProductStore` locally): one transaction replaces the interval in `odp.service_requests_published`, and the view lists the ten contract columns by name.
- `publish-product` takes the same interval as `build-intermediate` (`--start`, exclusive `--end`). It publishes only if the gate passes, and a failure leaves the earlier published rows and the view unchanged. An interval with no staged rows fails; it is never published as empty.
- The gate fails only on the rules in ADR 0003. Null rates, the reject count, row count, and new status values are reported, never enforced. Do not add a row-count floor or other invented threshold; the coordinate limits are geographic bounds.
- Quality reports and logs hold counts, never row content. Keep the gate checks pure Polars functions of the staged rows.
- Every publish attempt, passed or failed, adds one row to `audit.quality_reports`. Rows in the `audit` schema are only ever added, never replaced or deleted, and the schema stays out of `odp`.

### Google Cloud rules

- Everything lives in `europe-west2`. Dataset names come from [ADR 0004](docs/adr/0004-name-the-schemas-after-the-ports.md) and are fixed in the BigQuery SQL files and in `infra/modules/warehouse`; change both together.
- Cloud code sits behind the store interfaces. The BigQuery stores use the `Warehouse` interface and SQL files under `sql/bigquery/<dataset>/`; the CLI is the only place that picks a backend, and cloud libraries load only inside `gcp.py` functions, so `--help` and the local backend need no credentials.
- BigQuery SQL lives in `sql/bigquery/<dataset>/<statement>.sql` and uses `@name` parameters (DuckDB's are `$name`). Load data through Parquet load jobs, not strings.
- Use Application Default Credentials. Never add service-account key files, tokens or a real project ID; the project, bucket and location come from options or `CIVIC_GCP_PROJECT`, `CIVIC_RAW_BUCKET` and `CIVIC_GCP_LOCATION`.
- Terraform state is remote: the state bucket name is passed with `-backend-config` and is never committed. `*.tfvars` and state stay ignored. The runtime service account gets the narrowest roles at bucket or dataset level and has no key. Run `make infra-check` after changing `infra/`; a maintainer reviews `terraform plan`.
- The cloud stores are not tested against BigQuery in CI. Say so when reporting; compare a bounded cloud batch with the local result.

### Release and deployment rules

- The version lives only in `pyproject.toml`. A change that users could notice adds a line under `[Unreleased]` in `CHANGELOG.md`; a release moves it under the new version and bumps the version in the same pull request ([ADR 0006](docs/adr/0006-deploy-and-release-from-github-actions.md)). Never tag a release or push an image by hand.
- Workflows use Workload Identity Federation and repository variables, never keys or secrets, and pin actions by commit SHA. Terraform is applied by `terraform.yml` only after approval of the `production` environment; the first apply of a new project is manual.

### Scheduling and observability rules

- `run-daily` calls the three pipelines' `run` functions in process, never the CLI, and stops at the first failing stage with `DailyRunFailed` naming it. The window is `--lookback-days` before `--as-of` (default today in New York), end exclusive.
- The lookback (`DEFAULT_LOOKBACK_DAYS`), the schedule and the job timeout are unmeasured placeholders. Do not call them measured, and do not publish a freshness SLA, until the source's update times and revision lag are measured, with dates, as point-in-time numbers.
- Every stage logs through `log_run` in `run_log.py`: stage, run ID, bounds, outcome, counts, duration. Counts and exception class names only, never row content or exception messages from the source. `CIVIC_LOG_FORMAT=json` selects the JSON format that Cloud Logging reads.
- The Cloud Run Job has one task and no retry. Scheduler retries only a failed start. There are no alerts in this part.
- `run-daily` uses `--retries` (or `CIVIC_RETRIES`) for bounded per page source retries; this does not change the Cloud Run task retry policy.

## Architecture constraints

- Keep the installable package under `src/civic_service_requests/`; keep the Typer CLI thin.
- Each pipeline is a package, `pipelines/<name>/`: `context.py`, `read.py`, `transform.py`, `write.py` for its steps, and `pipeline.py` with `build_pipeline` and `run`. Add `transform.py` only when there is a transform. Code shared by pipelines (manifest, raw store, source) sits at the package root. Other code imports a pipeline through its `__init__.py`; the CLI may also import its default constants from `context.py`, or from `batch.py` for the window and run ID shared by every pipeline's context.
- SQL that a store runs lives in `src/civic_service_requests/sql/<schema>/<statement>.sql`, loaded with `load_sql`, with DuckDB named parameters (`$name`). Do not build SQL from strings in Python; a path or identifier cannot be a parameter, so pass data through Parquet files, as the stores do.
- Read [the coding standards](CODING_STANDARDS.md) before writing or reviewing Python or tests.
- Use Pydantic at command and pipeline boundaries.
- The project is local first: the local backend is the default and needs no cloud account. Cloud dependencies and infrastructure belong to part 6 and later.
- Keep consumer-facing output separate from raw files and internal intermediate data.
- Make writes safe to retry. The live NYC source can change older rows, so never imply that created-date filtering alone gives a freshness guarantee.
- Do not publish a freshness SLA until source changes and schedule behavior have been measured.

## Python workflow

- Use Python 3.14 for the current supported runtime and respect the range in `pyproject.toml`.
- Manage dependencies and the environment with uv. Pin direct dependencies in `pyproject.toml`, update `uv.lock`, and use `uv sync --locked` for normal installs. Add a dependency only in the part that first uses it.
- Keep Ruff configuration in `pyproject.toml`; run `make check` (lint, format, Pyrefly types, tests) before every commit; CI runs the same target on every pull request.
- Put runtime code in the source package. Keep storage behind small interfaces so command help and pure transformations do not need credentials.
- Add meaningful checks for parsing, row quality, idempotency, and manifest handling when those features are implemented.

## Security and operations

- Never add service-account key files, tokens, or real project identifiers.
- Do not log source row payloads or credentials. Log run identifiers, requested bounds, counts, duration, and outcome.
- Keep local data, `.env` files, build output, virtual environments, and caches out of Git. `.scratch/` and `.claude/` are ignored.

## Documentation

- Keep `product.yaml`, [the data product contract](docs/data-product.md), and [the architecture](docs/architecture.md) aligned.
- Label proposed values and cost estimates. Do not invent a source row count, measured cost, contact, or operational result.
- Link technical claims to primary NYC Open Data, Python, package, or (from part 6) Google Cloud documentation. Masoora documentation is at <https://ahmedtilal.github.io/masoora/>.
- Keep the series roadmap aligned with the workspace product architecture and with the articles in `/Users/ahmed/workspace/atosman/content/articles`.

## Agent skills

### Issue tracker

Issues live in GitHub Issues, with one milestone per part of the series. See `docs/agents/issue-tracker.md`. `.scratch/` is for local notes only and is gitignored.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repo; read the root `GLOSSARY.md` and relevant ADRs in `docs/adr/`. See `docs/agents/domain.md`.
