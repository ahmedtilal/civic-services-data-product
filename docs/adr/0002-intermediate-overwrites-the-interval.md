# 0002. Intermediate overwrites the interval

Status: accepted (part 4). The schema was called `staging` when this was written; [ADR 0004](0004-name-the-schemas-after-the-ports.md) renamed it `intermediate`.

## Context

`build-intermediate` turns raw pages into the `intermediate` schema. A scheduler such as Airflow will call it with one data interval (`data_interval_start`, `data_interval_end`) and will retry and backfill intervals. The live source can change older rows, drop rows from a window, or move a row to another created date, so intermediate needs a rule that makes a repeat of an interval safe and keeps intermediate close to the source.

## Decision

- **Overwrite the interval.** One transaction deletes the `intermediate.service_requests` rows whose `created_at` is in `[window_start, window_end)`, inserts the accepted rows of the latest complete run for exactly that window, and replaces that window's rows in `intermediate.rejects`. Any failure rolls back and leaves the earlier rows in place.
- **`request_id` stays unique.** The insert is an upsert on `request_id`, so a request that moved from another interval to this one replaces its old row. Rows in other intervals are otherwise untouched.
- **Exact window match.** The build reads the latest complete run whose window equals the interval. It fails when there is none and never falls back to another window.
- **Rows are checked against the manifest.** Each page's size and SHA-256 must match the manifest before it is parsed.
- **Rejects are reported, not fatal.** A row with no `unique_key` or an unparseable `created_date` goes to `intermediate.rejects` with its page path and row number, never its payload. The rest of the interval is built.
- **No row-count guard yet.** A short complete run replaces the interval, as in any partition overwrite. The log reports rows deleted and inserted, and raw keeps every run for comparison. A threshold would be an invented value, so the quality gate in part 5 decides whether to add one. [ADR 0003](0003-publish-a-gated-snapshot.md) decides against a floor.

## Consequences

- Rerunning or backfilling an interval gives the same intermediate rows, and picks up source corrections and dropped rows.
- A request whose created date moves between two intervals is correct once both are rebuilt. Until then it sits under its old or its new interval, never twice.
- Rejects are replaced only for a build with the same `window_start` and `window_end`, because a rejected row may have no usable created date. Rebuilding with a different, overlapping window can leave the earlier window's rejects in place, so schedulers should use fixed intervals.
- A `closed_date`, `latitude`, or `longitude` that does not parse becomes null and is not counted. Only a missing `unique_key` or an unparseable `created_date` rejects a row, as the contract says. Part 5's quality checks can report these nulls.
- Intermediate holds no history. To see what changed between two builds, compare the raw runs.
