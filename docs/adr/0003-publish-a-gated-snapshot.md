# 0003. Publish a gated snapshot, one interval at a time

Status: accepted (part 5)

## Context

Consumers read `odp.civic_service_requests`. A view defined directly over `intermediate.service_requests` would show every later `build-intermediate` overwrite at once, so a quality check run when the view was defined would protect nothing afterwards. A scheduler such as Airflow also passes one data interval at a time ([ADR 0002](0002-intermediate-overwrites-the-interval.md)).

## Decision

- **A snapshot table behind the view.** `publish-product` copies gated rows into `odp.service_requests_published`. The view `odp.civic_service_requests` selects the ten contract columns from it by name, so processing columns such as `publish_run_id` stay out of the contract. Consumers only see data that passed the gate.
- **One interval.** `publish-product --start --end` reads that interval from intermediate, checks it, and in one transaction replaces the interval in the snapshot. `request_id` stays unique: the insert is an upsert, so a request that moved intervals replaces its old row. Any failure rolls back and leaves the earlier rows and the view as they were.
- **The gate fails on contract rules only.** An interval with no rows, a missing `request_id` or `created_at`, a repeated `request_id`, and a latitude outside -90..90 or a longitude outside -180..180. The coordinate limits are geographic bounds, not tuned thresholds.
- **Everything else is reported, not enforced.** Row count, the null rate of `closed_at`, `latitude` and `longitude`, the number of rejects recorded for the interval, and status values not yet in the snapshot. The contract treats status as open-ended, so a new value is surfaced for review and never rejected.
- **No row-count floor.** Part 4 deferred this question here. Any minimum would be an invented number, so the gate has none. An operator can compare the reported count with earlier runs.
- **Reports carry counts, never rows.** A failed check says how many rows broke a rule, so source payloads stay out of logs and messages.
- **Every report is kept.** Each publish attempt adds one row to `audit.quality_reports`: run ID, interval, outcome (`published` or `failed`), time, row count, rejects, failures, null rates, and new statuses. A failed gate is recorded before the run stops, in its own commit, so the rollback cannot discard it. The table is in its own `audit` schema, outside the consumer contract, and is only ever added to ([ADR 0004](0004-name-the-schemas-after-the-ports.md)).

## Consequences

- Intermediate can be rebuilt freely. Consumers see a change only after `publish-product` passes for that interval.
- The snapshot holds a second copy of the published rows. At local scale that is acceptable; part 6 revisits it for BigQuery.
- A rejected build leaves the last good interval published, which is also what a consumer sees while a bad interval waits for a fix.
- An interval that was never built fails the gate as empty. It is not published as zero rows, and the failed attempt is still recorded.
- The audit table is the product's first history. [ADR 0002](0002-intermediate-overwrites-the-interval.md) says the intermediate layer keeps none; this table keeps the quality outcome of every publish, one small row per run, so an operator can compare counts and null rates over time. The record is written in a separate commit from the publish, so a crash between the two can leave published rows with no report.
- The first publish of a status value reports it as new once. A republish of the same interval no longer reports it.
