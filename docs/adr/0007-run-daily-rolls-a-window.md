# 0007. `run-daily` rolls a window and calls the pipelines in process

Status: accepted (part 7)

## Context

The source can change rows after their created date, so a run that only fetches yesterday would never see those changes. The three commands also each take the same interval, so a daily job could run them one after another.

## Decision

- `run-daily` runs `land-raw`, `build-intermediate` and `publish-product` in one process, by calling each pipeline's `run`. It does not start the CLI again.
- Every run covers a rolling window: `--lookback-days` days before `--as-of`, end exclusive, with `--as-of` defaulting to today in New York. Each stage gets the same window.
- The first failing stage stops the run, and the CLI exits 1 naming that stage. Nothing is cleaned up. Because every stage is safe to repeat, recovery is to run again.
- The Cloud Run Job does not retry a failed task. Cloud Scheduler retries only a failed start request.
- Each stage keeps its own run ID, so a log line identifies exactly one stage's run.
- The lookback and the schedule are placeholders until measured, and no freshness SLA is published.

## Consequences

- Overlapping windows repeat work: each day lands the whole window again, as a new raw run.
- A failure is visible and stays failed until someone reruns it. Without alerts, someone has to look.
- One stage's failure never undoes another's earlier output, so a partial run can leave raw and intermediate newer than the published rows.
