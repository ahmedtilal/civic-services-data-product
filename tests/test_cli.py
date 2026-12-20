import logging
import re

import duckdb
import pytest
from typer.testing import CliRunner

from civic_service_requests import cli
from civic_service_requests.raw_store import LocalRawStore


def invoke(*args: str):
    return CliRunner().invoke(cli.app, ["land-raw", *args])


def invoke_build(*args: str):
    return CliRunner().invoke(cli.app, ["build-intermediate", *args])


def test_build_invalid_window_exits_2_with_the_reason():
    result = invoke_build("--start", "2025-01-08", "--end", "2025-01-08")

    assert result.exit_code == 2
    assert "Invalid options: window_end must be after window_start" in result.output


def test_build_without_a_complete_run_exits_1_and_says_so(tmp_path):
    result = invoke_build(
        "--raw-dir", str(tmp_path / "raw"), "--db-path", str(tmp_path / "c.duckdb")
    )

    assert result.exit_code == 1
    assert "Build" in result.output
    assert "NoCompleteRun: no complete run for 2025-01-01..2025-01-08" in result.output


def test_build_reports_accepted_and_rejected_counts(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1, 2]))
    paths = ["--raw-dir", str(tmp_path / "raw")]
    assert invoke(*paths).exit_code == 0

    result = invoke_build(*paths, "--db-path", str(tmp_path / "c.duckdb"))

    assert result.exit_code == 0
    assert "2 accepted, 0 rejected" in result.output


def test_help_works_without_credentials():
    result = invoke("--help")

    assert result.exit_code == 0
    # Typer forces colour on GitHub Actions, which splits option names.
    assert "--retries" in re.sub(r"\x1b\[[0-9;]*m", "", result.output)


def test_invalid_window_exits_2_with_the_reason():
    result = invoke("--start", "2025-01-08", "--end", "2025-01-08")

    assert result.exit_code == 2
    assert "Invalid options: window_end must be after window_start" in result.output


def test_stopped_run_exits_1_and_reports_it_incomplete(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1], fail_pages={0: 1}))

    result = invoke("--raw-dir", str(tmp_path))

    assert result.exit_code == 1
    assert "is incomplete: ConnectionError" in result.output


def test_complete_run_reports_its_size_and_silences_request_urls(
    monkeypatch, make_source, tmp_path
):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1]))

    result = invoke("--raw-dir", str(tmp_path))

    assert result.exit_code == 0
    assert "1 rows in 1 page\n" in result.output
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)


def invoke_publish(*args: str):
    return CliRunner().invoke(cli.app, ["publish-product", *args])


def test_publish_invalid_window_exits_2_with_the_reason():
    result = invoke_publish("--start", "2025-01-08", "--end", "2025-01-08")

    assert result.exit_code == 2
    assert "Invalid options: window_end must be after window_start" in result.output


def test_publish_with_nothing_built_exits_1_and_says_the_gate_failed(tmp_path):
    result = invoke_publish("--db-path", str(tmp_path / "c.duckdb"))

    assert result.exit_code == 1
    assert "Publish" in result.output
    assert "QualityCheckFailed" in result.output


def test_publish_reports_how_many_rows_were_published(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1, 2]))
    paths = ["--raw-dir", str(tmp_path / "raw")]
    database = ["--db-path", str(tmp_path / "c.duckdb")]
    assert invoke(*paths).exit_code == 0
    assert invoke_build(*paths, *database).exit_code == 0

    result = invoke_publish(*database)

    assert result.exit_code == 0
    assert "2 rows published" in result.output


def test_gcp_landing_needs_a_bucket_and_says_which_option_is_missing(monkeypatch):
    monkeypatch.delenv("CIVIC_RAW_BUCKET", raising=False)

    result = invoke("--backend", "gcp")

    assert result.exit_code == 2
    assert "--bucket" in result.output


def test_gcp_build_and_publish_need_a_project(monkeypatch):
    monkeypatch.delenv("CIVIC_GCP_PROJECT", raising=False)

    built = invoke_build("--backend", "gcp", "--bucket", "raw")
    published = invoke_publish("--backend", "gcp")

    assert (built.exit_code, published.exit_code) == (2, 2)
    assert "--project" in built.output and "--project" in published.output


def test_gcp_landing_writes_to_the_bucket_store_and_not_to_disk(monkeypatch, make_source, tmp_path):
    seen = {}

    def fake_raw_store(project, bucket):
        seen.update(project=project, bucket=bucket)
        return LocalRawStore(tmp_path / "bucket")

    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1]))
    monkeypatch.setattr(cli, "gcp_raw_store", fake_raw_store)
    monkeypatch.chdir(tmp_path)

    result = invoke("--backend", "gcp", "--bucket", "raw", "--project", "p")

    assert result.exit_code == 0
    assert seen == {"project": "p", "bucket": "raw"}
    assert len(list((tmp_path / "bucket").iterdir())) == 1
    assert not (tmp_path / "data").exists()


def invoke_daily(*args: str):
    return CliRunner().invoke(cli.app, ["run-daily", *args])


def test_daily_runs_every_stage_and_reports_the_window(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1, 2]))

    result = invoke_daily(
        "--as-of",
        "2025-01-05",
        "--lookback-days",
        "3",
        "--raw-dir",
        str(tmp_path / "raw"),
        "--db-path",
        str(tmp_path / "c.duckdb"),
    )

    assert result.exit_code == 0
    assert "Daily run complete for 2025-01-02..2025-01-05: 2 rows published" in result.output


def test_daily_retries_a_failed_page_and_publishes_its_data(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1], fail_pages={0: 1}))

    result = invoke_daily(
        "--as-of",
        "2025-01-05",
        "--retries",
        "1",
        "--raw-dir",
        str(tmp_path / "raw"),
        "--db-path",
        str(tmp_path / "c.duckdb"),
    )

    assert result.exit_code == 0
    assert "1 rows published" in result.output
    with duckdb.connect(str(tmp_path / "c.duckdb"), read_only=True) as connection:
        published = connection.execute(
            "SELECT request_id FROM odp.civic_service_requests"
        ).fetchall()
    assert published == [("1",)]


def test_daily_retries_can_come_from_the_environment(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1], fail_pages={0: 1}))
    monkeypatch.setenv("CIVIC_RETRIES", "1")

    result = invoke_daily(
        "--as-of",
        "2025-01-05",
        "--raw-dir",
        str(tmp_path / "raw"),
        "--db-path",
        str(tmp_path / "c.duckdb"),
    )

    assert result.exit_code == 0
    assert "1 rows published" in result.output


def test_daily_cli_retries_override_the_environment(monkeypatch, make_source, tmp_path):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1], fail_pages={0: 1}))
    monkeypatch.setenv("CIVIC_RETRIES", "1")

    result = invoke_daily(
        "--as-of",
        "2025-01-05",
        "--retries",
        "0",
        "--raw-dir",
        str(tmp_path / "raw"),
        "--db-path",
        str(tmp_path / "c.duckdb"),
    )

    assert result.exit_code == 1
    assert "Daily run failed at land-raw" in result.output


def test_daily_names_the_failed_stage_and_exits_1(monkeypatch, make_source, tmp_path):
    monkeypatch.delenv("CIVIC_RETRIES", raising=False)
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: make_source([1], fail_pages={0: 1}))

    result = invoke_daily(
        "--as-of",
        "2025-01-05",
        "--raw-dir",
        str(tmp_path / "raw"),
        "--db-path",
        str(tmp_path / "c.duckdb"),
    )

    assert result.exit_code == 1
    assert "Daily run failed at land-raw: ConnectionError: boom" in result.output


def test_daily_rejects_a_lookback_below_one_before_any_request(monkeypatch):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: pytest.fail("no request expected"))

    result = invoke_daily("--lookback-days", "0")

    assert result.exit_code == 2
    assert "Invalid option lookback_days" in result.output


@pytest.mark.parametrize("retries", ["-1", "11"])
def test_daily_rejects_out_of_range_retries_before_any_request(monkeypatch, retries):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: pytest.fail("no request expected"))

    result = invoke_daily("--retries", retries)

    assert result.exit_code == 2


def test_daily_rejects_invalid_retry_environment_before_any_request(monkeypatch):
    monkeypatch.setattr(cli, "NycOpenDataSource", lambda: pytest.fail("no request expected"))
    monkeypatch.setenv("CIVIC_RETRIES", "invalid")

    result = invoke_daily()

    assert result.exit_code == 2
