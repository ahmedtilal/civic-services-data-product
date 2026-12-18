"""Command-line entry point for the Civic Service Requests project."""

import logging
from pathlib import Path
from typing import Annotated, Any

import typer
from masoora import StepExecutionError
from pydantic import ValidationError

from civic_service_requests import __version__
from civic_service_requests.batch import DEFAULT_WINDOW_END, DEFAULT_WINDOW_START, BatchContext
from civic_service_requests.intermediate_store import DEFAULT_DB_PATH, DuckDbIntermediateStore
from civic_service_requests.pipelines import build_intermediate, land_raw, publish_product
from civic_service_requests.pipelines.land_raw.context import DEFAULT_PAGE_SIZE, DEFAULT_RETRIES
from civic_service_requests.product_store import DuckDbProductStore
from civic_service_requests.raw_store import DEFAULT_RAW_DIR, LocalRawStore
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
    typer.echo("Checkpoint: part 5, local output port")


@app.command()
def version() -> None:
    """Show the installed CLI version."""
    typer.echo(__version__)


def _build_context[ContextT: BatchContext](
    context_class: type[ContextT], **options: Any
) -> ContextT:
    """Validate options before any request, turning errors into a message and exit code 2."""
    try:
        return context_class(**options)
    except ValidationError as exc:
        for error in exc.errors():
            option = ".".join(map(str, error["loc"]))
            label = f"Invalid option {option}" if option else "Invalid options"
            typer.echo(f"{label}: {error['msg'].removeprefix('Value error, ')}", err=True)
        raise typer.Exit(2) from exc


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
) -> None:
    """Land one batch of NYC 311 source pages and a manifest in the local raw store."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # httpx logs each request URL at INFO; run logs carry only run facts.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    context = _build_context(
        land_raw.LandRawContext,
        window_start=start,
        window_end=end,
        page_size=page_size,
        retries=retries,
    )

    source = NycOpenDataSource()
    try:
        manifest = land_raw.run(context, source, LocalRawStore(raw_dir))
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
) -> None:
    """Overwrite one interval of intermediate from its latest complete raw run."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    context = _build_context(
        build_intermediate.BuildIntermediateContext, window_start=start, window_end=end
    )
    try:
        summary = build_intermediate.run(
            context, LocalRawStore(raw_dir), DuckDbIntermediateStore(db_path)
        )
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
) -> None:
    """Check one interval of intermediate and, if it passes, publish it to the output port."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    context = _build_context(
        publish_product.PublishProductContext, window_start=start, window_end=end
    )
    try:
        summary = publish_product.run(
            context, DuckDbIntermediateStore(db_path), DuckDbProductStore(db_path)
        )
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


def main() -> None:
    """Run the civic-data command-line application."""
    app()
