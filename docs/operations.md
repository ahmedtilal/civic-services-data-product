# Operations

How the daily job runs, what its logs say, and how to recover a failed run. Part 7 of the series.

## What runs

Cloud Scheduler starts the Cloud Run Job `civic-data-daily` once a day. The job runs the CLI image as the keyless runtime service account, with `civic-data run-daily --backend gcp`. One task, no automatic task retry: a failed execution stays failed until a person reruns it. The daily command can retry individual failed source pages.

`run-daily` calls the three pipelines in process, in order, over one rolling window ([ADR 0007](adr/0007-run-daily-rolls-a-window.md)):

1. `land-raw` writes a new raw run for the window.
2. `build-intermediate` overwrites the window in `intermediate` from the latest complete run for that window.
3. `publish-product` checks the window against the quality gate and, if it passes, replaces the window in `odp`.

The window is the `--lookback-days` days before `--as-of`, which defaults to today in New York, because the source's created dates are New York dates. The end is exclusive, so a run on 2025-01-05 with a lookback of 3 covers 2025-01-02 to 2025-01-04.

The first failing stage stops the run. Later stages do not run, and the earlier stages' output stays: an incomplete raw run is kept and ignored, and a failed gate leaves the published rows unchanged.

## Measured and unmeasured values

| Value | Setting | Status |
|---|---|---|
| Lookback | 3 days (`DEFAULT_LOOKBACK_DAYS`) | **Unmeasured placeholder.** How far back the source revises rows has not been measured. |
| Page retries | 0 (`var.daily_retries`, passed as `CIVIC_RETRIES`) | Defaults to zero; configure from 0 through 10. These retries apply to source pages, not Cloud Run tasks. |
| Schedule | `0 6 * * *`, UTC (`var.schedule`) | **Unmeasured placeholder.** The hour the source refreshes has not been measured. |
| Timeout | 3600 s (`var.job_timeout`) | **Proposed.** No run time has been measured. |

For a manual run, `--retries N` sets the per page retry count; `CIVIC_RETRIES=N` is equivalent, and the explicit option takes precedence. Invalid values fail before any source request.

No freshness SLA is published. The source can change older rows, so a daily run does not guarantee fresh data. Measure the source's update times and revision lag, record the dates, and then choose the lookback and schedule.

## Read a run

Each stage logs one line when it starts and one when it ends. In Cloud Run the line is JSON (`CIVIC_LOG_FORMAT=json`), with these fields and no row content:

`severity`, `message`, `stage`, `run_id`, `window_start`, `window_end`, `outcome` (`started`, `complete`, `failed`, `incomplete`), `duration_s`, stage counts (`rows`, `accepted`, `rejected`, `published`, and so on), `error` (an exception class name), and `execution` and `task_attempt` from Cloud Run.

In Logs Explorer:

```text
resource.type = "cloud_run_job"
resource.labels.job_name = "civic-data-daily"
jsonPayload.outcome = ("failed" OR "incomplete")
```

Add `jsonPayload.run_id = "<run id>"` to follow one stage, or `labels."run.googleapis.com/execution_name"` to follow one execution. Locally the same facts print as readable text.

## Recover a failed run

1. Find the failing line with the filter above. Its `stage` and `error` say what stopped.
2. Decide from the stage:

| Stage | Typical cause | What it left behind |
|---|---|---|
| `land-raw` (`incomplete`) | The source was unavailable or returned an error | An incomplete raw run, kept and ignored. Nothing downstream ran. |
| `build-intermediate` (`failed`) | No complete raw run for the window, or a page failed its size or checksum check | The earlier intermediate rows for the window. |
| `publish-product` (`failed`, `error=QualityCheckFailed`) | A gate rule failed | The earlier published rows and view. The failed attempt is a row in `audit.quality_reports`. |

3. Fix the cause. For a source outage, wait until the source answers.
4. Rerun. Every stage is safe to repeat, and a rerun lands a new raw run:

```sh
gcloud run jobs execute civic-data-daily --region europe-west2 --wait
```

   To rerun a past window, run the CLI with your Application Default Credentials: `civic-data run-daily --backend gcp --as-of 2025-01-05 --lookback-days 3`.

5. Check that it worked: the execution succeeded, the log shows `outcome=complete` for all three stages, and `audit.quality_reports` has a new row with the window and a passed outcome.

A missed day is also covered by the next scheduled run if it falls inside the lookback.

## Alerts

There are no alerts in this part. Check the Cloud Run job's execution list, or the Logs Explorer filter above. A failed or missing run is not announced.

## Optional: Grafana

Cloud Logging stays the source of truth. To explore it in Grafana Cloud, add the Google Cloud Logging data source with a separate identity that can only view logs, and keep its credentials in Grafana, not in this repository. A first panel: the lines above, filtered to `outcome` and grouped by `stage`, with `duration_s` and the counts. This needs no change to the job.
