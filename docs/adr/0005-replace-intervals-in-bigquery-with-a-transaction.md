# 0005. Replace intervals in BigQuery with a transaction

Status: accepted (part 6)

## Context

Parts 4 and 5 replace an interval of a table in one DuckDB transaction, so a failure leaves the earlier rows ([ADR 0002](0002-intermediate-overwrites-the-interval.md), [ADR 0003](0003-publish-a-gated-snapshot.md)). BigQuery has no connection to hold open, cannot read a Polars frame, does not enforce primary keys, and does not allow table or view DDL inside a transaction.

## Decision

- The stores keep their interfaces. `BigQueryIntermediateStore` and `BigQueryProductStore` implement `IntermediateStore` and `ProductStore`, and `GcsRawStore` implements `RawStore`. The pipelines do not change. The CLI picks the backend with `--backend local|gcp`; local is the default.
- The stores talk to BigQuery through a small `Warehouse` interface (`run` a statement with named parameters, `load_parquet` into a table), so tests run without a project.
- SQL stays in files, under `sql/bigquery/<dataset>/`, with named parameters. Tables are qualified with the dataset names from ADR 0004. A dataset cannot be a parameter, so the names are fixed constants shared with Terraform.
- Data goes in as Parquet, as locally: a load job replaces a scratch table (`load_accepted`, `load_rejects`, `load_published_rows`, all in `civic_services_intermediate`, so the consumer dataset holds only the product). Then one BigQuery script, `BEGIN TRANSACTION … COMMIT`, with an exception handler that rolls back and raises again, deletes the interval, merges the new rows by `request_id` and replaces the interval's rejects. A failure leaves the earlier rows.
- Tables are created with `CREATE TABLE IF NOT EXISTS` before the script, because DDL cannot run inside it. The consumer view is created or replaced only after a publish commits, so a first publish that fails leaves no view.
- `request_id` uniqueness is declared (`PRIMARY KEY … NOT ENFORCED`) and kept by the merge, not by the database. The quality gate already fails on a repeated `request_id`.
- Timestamps are `DATETIME`, matching the naive local timestamps. Quality reports are inserted only; the runtime account can edit the audit dataset, so append-only is a code rule here, not a permission.
- Scratch tables are overwritten by each run, so two writers for the same dataset at once would clash. One scheduled job per product is the design; part 7 sets concurrency to one.

## Consequences

- The BigQuery SQL is not run by the unit tests. A bounded cloud batch compared with the local result (as article 07 does) is the check that it works against BigQuery.
- The load job is not part of the transaction, so a failure between load and script leaves scratch rows that the next run overwrites.
- Local and cloud differ in type names and dialect, so each has its own SQL files.
