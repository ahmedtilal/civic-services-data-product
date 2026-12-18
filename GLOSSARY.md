# Civic Service Requests

One domain data product that publishes NYC 311 service requests for analysis. This glossary fixes the words used for landing source data.

## Language

**Batch**:
The bounded slice of source data requested, identified by a created-date window.
_Avoid_: Extract, load, pull

**Run**:
One attempt to land a batch, identified by a unique run ID. Several runs can target the same batch, and each keeps its own raw pages and manifest.
_Avoid_: Job, execution, extract

**Manifest**:
The record of what a run requested and received. It is written last, so its presence marks the run complete.
_Avoid_: Receipt, metadata file

**Complete run**:
A run whose pages were all written and recorded in a manifest. Only complete runs are read downstream.
_Avoid_: Successful run, finished run

**Incomplete run**:
A run with no manifest, usually because it stopped part-way. Downstream ignores it; its pages are kept for debugging.
_Avoid_: Failed run, partial run

**Interval**:
The window a scheduler hands to a build, such as an Airflow data interval. It is the same created-date window as a batch, with an exclusive end.
_Avoid_: Partition, slice

**Intermediate**:
The private DuckDB `intermediate` schema that holds validated, normalized rows. Building an interval replaces that interval's rows from the latest complete run.
_Avoid_: Warehouse, clean layer

**Reject**:
A source row that failed validation (no `unique_key`, or an unparseable `created_date`). It is recorded in `intermediate.rejects` by page path and row number, without its payload.
_Avoid_: Error row, bad record

**Quality gate**:
The checks `publish-product` runs on an interval of intermediate before publishing it. It fails only on contract rules (no rows, missing `request_id` or `created_at`, repeated `request_id`, coordinates outside the globe) and otherwise reports counts and null rates.
_Avoid_: Validation, threshold check

**Published snapshot**:
The rows that passed the quality gate, kept in the `odp` schema behind the view `odp.civic_service_requests`. Publishing an interval replaces that interval.
_Avoid_: Output table, mart

**Output port**:
The view `odp.civic_service_requests`, the only thing consumers read.
_Avoid_: Gold layer, serving table

**Latest complete run**:
For a given request, the complete run with the most recent retrieval time. Its version of the request replaces earlier ones, so a rerun picks up source corrections.
_Avoid_: Current run, newest run
