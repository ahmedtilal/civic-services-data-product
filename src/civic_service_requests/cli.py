"""Command-line entry point for the Civic Service Requests project."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
from masoora import StepExecutionError
from pydantic import BaseModel, ValidationError

from civic_service_requests import __version__
from civic_service_requests.batch import DEFAULT_WINDOW_END, DEFAULT_WINDOW_START
from civic_service_requests.daily import (
    DEFAULT_LOOKBACK_DAYS,
    DailyOptions,
    DailyRunFailed,
    run_daily,
    source_today,
)
from civic_service_requests.gcp import (
    DEFAULT_LOCATION,
    gcp_intermediate_store,
    gcp_product_store,
    gcp_raw_store,
)
from civic_service_requests.intermediate_store import (
    DEFAULT_DB_PATH,
    DuckDbIntermediateStore,
    IntermediateStore,
)
from civic_service_requests.pipelines import build_intermediate, land_raw, publish_product
from civic_service_requests.pipelines.land_raw.context import DEFAULT_PAGE_SIZE, DEFAULT_RETRIES
from civic_service_requests.product_store import DuckDbProductStore, ProductStore
from civic_service_requests.raw_store import DEFAULT_RAW_DIR, LocalRawStore, RawStore
from civic_service_requests.run_log import configure_logging
from civic_service_requests.source import NycOpenDataSource

app = typer.Typer(
    name="civic-data",
    help="Build and operate the Civic Service Requests data product.",
    no_args_is_help=True,
)


@app.command()
def about() -> None:
    """Show the product and current implementation checkpoint."""
    typer.echo("Civic Service Requests (civic_service_requests)")
    typer.echo("Series: Build a Data Platform on a Budget")
    typer.echo("Checkpoint: part 7, schedule and observe")


@app.command()
def version() -> None:
    """Show the installed CLI version."""
    typer.echo(__version__)


def _build_context[ContextT: BaseModel](context_class: type[ContextT], **options: Any) -> ContextT:
    """Validate options before any request, turning errors into a message and exit code 2."""
    try:
        return context_class(**options)
    except ValidationError as exc:
        for error in exc.errors():
            option = ".".join(map(str, error["loc"]))
            label = f"Invalid option {option}" if option else "Invalid options"
            typer.echo(f"{label}: {error['msg'].removeprefix('Value error, ')}", err=True)
        raise typer.Exit(2) from exc


class Backend(StrEnum):
    LOCAL = "local"
    GCP = "gcp"


BackendOption = Annotated[
    Backend, typer.Option(help="Where raw files and tables live: local files or Google Cloud.")
]
ProjectOption = Annotated[
    str | None,
    typer.Option(envvar="CIVIC_GCP_PROJECT", help="Google Cloud project ID (--backend gcp)."),
]
BucketOption = Annotated[
    str | None,
    typer.Option(envvar="CIVIC_RAW_BUCKET", help="Raw Cloud Storage bucket (--backend gcp)."),
]
LocationOption = Annotated[
    str, typer.Option(envvar="CIVIC_GCP_LOCATION", help="BigQuery location (--backend gcp).")
]


def _require(option: str, value: str | None) -> str:
    if not value:
        typer.echo(f"Invalid option {option}: required with --backend gcp", err=True)
        raise typer.Exit(2)
    return value


def _raw_store(
    backend: Backend, raw_dir: Path, project: str | None, bucket: str | None
) -> RawStore:
    if backend is Backend.LOCAL:
        return LocalRawStore(raw_dir)
    return gcp_raw_store(project, _require("--bucket", bucket))


def _intermediate_store(
    backend: Backend, db_path: Path, project: str | None, location: str
) -> IntermediateStore:
    if backend is Backend.LOCAL:
        return DuckDbIntermediateStore(db_path)
    return gcp_intermediate_store(_require("--project", project), location)


def _product_store(
    backend: Backend, db_path: Path, project: str | None, location: str
) -> ProductStore:
    if backend is Backend.LOCAL:
        return DuckDbProductStore(db_path)
    return gcp_product_store(_require("--project", project), location)


@app.command("land-raw")
def land_raw_command(
    start: Annotated[
        str, typer.Option(help="First created date in the batch (YYYY-MM-DD).")
    ] = DEFAULT_WINDOW_START.isoformat(),
    end: Annotated[
        str, typer.Option(help="Created date after the batch (YYYY-MM-DD, exclusive).")
    ] = DEFAULT_WINDOW_END.isoformat(),
    page_size: Annotated[int, typer.Option(help="Rows per CSV page.")] = DEFAULT_PAGE_SIZE,
    retries: Annotated[
        int, typer.Option(help="Retries per page before the run stops.")
    ] = DEFAULT_RETRIES,
    raw_dir: Annotated[Path, typer.Option(help="Local raw store root.")] = DEFAULT_RAW_DIR,
    backend: BackendOption = Backend.LOCAL,
    project: ProjectOption = None,
    bucket: BucketOption = None,
) -> None:
    """Land one batch of NYC 311 source pages and a manifest in the raw store."""
    configure_logging()
    context = _build_context(
        land_raw.LandRawContext,
        window_start=start,
        window_end=end,
        page_size=page_size,
        retries=retries,
    )

    raw_store = _raw_store(backend, raw_dir, project, bucket)
    source = NycOpenDataSource()
    try:
        manifest = land_raw.run(context, source, raw_store)
    except StepExecutionError as exc:
        typer.echo(
            f"Run {context.run_id} is incomplete: {type(exc.original).__name__}: {exc.original}",
            err=True,
        )
        raise typer.Exit(1) from exc
    finally:
        source.close()
    pages = len(manifest.pages)
    typer.echo(
        f"Run {manifest.run_id} complete: {manifest.total_rows} rows "
        f"in {pages} {'page' if pages == 1 else 'pages'}"
    )


@app.command("build-intermediate")
def build_intermediate_command(
    start: Annotated[
        str, typer.Option(help="First created date in the interval (YYYY-MM-DD).")
    ] = DEFAULT_WINDOW_START.isoformat(),
    end: Annotated[
        str, typer.Option(help="Created date after the interval (YYYY-MM-DD, exclusive).")
    ] = DEFAULT_WINDOW_END.isoformat(),
    raw_dir: Annotated[Path, typer.Option(help="Local raw store root.")] = DEFAULT_RAW_DIR,
    db_path: Annotated[
        Path, typer.Option(help="DuckDB file holding intermediate.")
    ] = DEFAULT_DB_PATH,
    backend: BackendOption = Backend.LOCAL,
    project: ProjectOption = None,
    bucket: BucketOption = None,
    location: LocationOption = DEFAULT_LOCATION,
) -> None:
    """Overwrite one interval of intermediate from its latest complete raw run."""
    configure_logging()
    context = _build_context(
        build_intermediate.BuildIntermediateContext, window_start=start, window_end=end
    )
    # Check every cloud option before any client exists.
    intermediate_store = _intermediate_store(backend, db_path, project, location)
    raw_store = _raw_store(backend, raw_dir, project, bucket)
    try:
        summary = build_intermediate.run(context, raw_store, intermediate_store)
    except StepExecutionError as exc:
        typer.echo(
            f"Build {context.run_id} failed: {type(exc.original).__name__}: {exc.original}",
            err=True,
        )
        raise typer.Exit(1) from exc
    reasons = ", ".join(
        f"{reason}: {count}" for reason, count in sorted(summary.rejects_by_reason.items())
    )
    typer.echo(
        f"Build {context.run_id} complete from run {summary.source_run_id}: "
        f"{summary.accepted} accepted, {summary.rejected} rejected"
        + (f" ({reasons})" if reasons else "")
    )


@app.command("publish-product")
def publish_product_command(
    start: Annotated[
        str, typer.Option(help="First created date in the interval (YYYY-MM-DD).")
    ] = DEFAULT_WINDOW_START.isoformat(),
    end: Annotated[
        str, typer.Option(help="Created date after the interval (YYYY-MM-DD, exclusive).")
    ] = DEFAULT_WINDOW_END.isoformat(),
    db_path: Annotated[
        Path, typer.Option(help="DuckDB file holding the intermediate and odp schemas.")
    ] = DEFAULT_DB_PATH,
    backend: BackendOption = Backend.LOCAL,
    project: ProjectOption = None,
    location: LocationOption = DEFAULT_LOCATION,
) -> None:
    """Check one interval of intermediate and, if it passes, publish it to the output port."""
    configure_logging()
    context = _build_context(
        publish_product.PublishProductContext, window_start=start, window_end=end
    )
    intermediate_store = _intermediate_store(backend, db_path, project, location)
    product_store = _product_store(backend, db_path, project, location)
    try:
        summary = publish_product.run(context, intermediate_store, product_store)
    except StepExecutionError as exc:
        typer.echo(
            f"Publish {context.run_id} failed: {type(exc.original).__name__}: {exc.original}",
            err=True,
        )
        raise typer.Exit(1) from exc
    report = summary.report
    rates = ", ".join(f"{name} {rate:.1%}" for name, rate in report.null_rates.items())
    typer.echo(
        f"Publish {context.run_id} complete: {summary.published} rows published "
        f"({report.rejected} rejects recorded; null rates: {rates})"
    )
    if report.new_statuses:
        typer.echo(f"New status values to review: {', '.join(report.new_statuses)}")


@app.command("run-daily")
def run_daily_command(
    as_of: Annotated[
        str | None,
        typer.Option(
            help="Today (YYYY-MM-DD); the window ends before it. Default: today in New York."
        ),
    ] = None,
    lookback_days: Annotated[
        int, typer.Option(help="Days before --as-of to land, build and publish again.")
    ] = DEFAULT_LOOKBACK_DAYS,
    page_size: Annotated[int, typer.Option(help="Rows per CSV page.")] = DEFAULT_PAGE_SIZE,
    retries: Annotated[
        int,
        typer.Option(
            envvar="CIVIC_RETRIES",
            min=0,
            max=10,
            help="Retries per source page before landing stops (0-10).",
        ),
    ] = DEFAULT_RETRIES,
    raw_dir: Annotated[Path, typer.Option(help="Local raw store root.")] = DEFAULT_RAW_DIR,
    db_path: Annotated[
        Path, typer.Option(help="DuckDB file holding intermediate and odp.")
    ] = DEFAULT_DB_PATH,
    backend: BackendOption = Backend.LOCAL,
    project: ProjectOption = None,
    bucket: BucketOption = None,
    location: LocationOption = DEFAULT_LOCATION,
) -> None:
    """Land, build and publish a rolling window ending before today, stopping at the first failure."""
    configure_logging()
    options = _build_context(
        DailyOptions,
        as_of=as_of or source_today().isoformat(),
        lookback_days=lookback_days,
        retries=retries,
    )
    raw_store = _raw_store(backend, raw_dir, project, bucket)
    intermediate_store = _intermediate_store(backend, db_path, project, location)
    product_store = _product_store(backend, db_path, project, location)
    source = NycOpenDataSource()
    try:
        summary = run_daily(
            as_of=options.as_of,
            lookback_days=options.lookback_days,
            retries=options.retries,
            source=source,
            raw=raw_store,
            intermediate=intermediate_store,
            products=product_store,
        )
    except DailyRunFailed as exc:
        typer.echo(f"Daily run failed at {exc.stage}: {exc.detail}", err=True)
        raise typer.Exit(1) from exc
    finally:
        source.close()
    typer.echo(
        f"Daily run complete for {summary.window_start}..{summary.window_end}: "
        f"{summary.published.published} rows published"
    )


def main() -> None:
    """Run the civic-data command-line application."""
    app()
