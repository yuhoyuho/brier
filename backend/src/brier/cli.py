"""`brier` command line. Each batch step runs on its own and is safe to repeat."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

import typer

from brier import batch
from brier.calendar import load_calendar
from brier.db import get_engine
from brier.settings import SYNTHETIC, load_settings
from brier.sources import synthetic

app = typer.Typer(help="Brier batch: synthetic data, ingest, labels and walk-forward backtests.", no_args_is_help=True)
calendar_app = typer.Typer(help="Trading calendar.", no_args_is_help=True)
synth_app = typer.Typer(help="Synthetic data.", no_args_is_help=True)
labels_app = typer.Typer(help="Labels.", no_args_is_help=True)
app.add_typer(calendar_app, name="calendar")
app.add_typer(synth_app, name="synth")
app.add_typer(labels_app, name="labels")

DateOption = Annotated[str, typer.Option(help="YYYY-MM-DD")]


def _date(value: str) -> date:
    return date.fromisoformat(value)


def _emit(**fields: object) -> None:
    typer.echo(json.dumps(fields, ensure_ascii=False, default=str, sort_keys=True))


@calendar_app.command("sync")
def calendar_sync() -> None:
    """Load configs/krx_calendar.yaml into trading_calendar."""
    calendar = load_calendar()
    with get_engine().begin() as conn:
        days = batch.sync_calendar(conn, calendar)
    _emit(step="calendar sync", version=calendar.version, days=days)


@synth_app.command("generate")
def synth_generate(
    seed: Annotated[int, typer.Option()] = 42,
    tickers: Annotated[int, typer.Option()] = 10,
    from_: Annotated[str, typer.Option("--from", help="YYYY-MM-DD")] = "2021-01-04",
    to: DateOption = "2026-11-27",
) -> None:
    """Write deterministic synthetic bars in the FSC response shape to BRIER_DATA_DIR."""
    settings = load_settings()
    document = synthetic.generate(seed, tickers, _date(from_), _date(to), load_calendar())
    path = synthetic.data_file(settings.data_dir)
    digest = synthetic.write_document(document, path)
    _emit(step="synth generate", path=str(path), sha256=digest, rows=document["response"]["body"]["totalCount"])


@app.command("ingest")
def ingest(
    source: Annotated[str, typer.Option(help="synthetic (fsc arrives in P04)")],
    from_: Annotated[str, typer.Option("--from", help="YYYY-MM-DD")],
    to: DateOption,
) -> None:
    """Upsert bars into daily_prices. Re-ingesting keeps each bar's first ingest time."""
    settings = load_settings()
    if source != SYNTHETIC:
        raise typer.BadParameter("only --source synthetic is implemented", param_hint="--source")
    if settings.dataset != SYNTHETIC:
        raise typer.BadParameter(f"DATASET={settings.dataset} does not match --source {source}")
    calendar = load_calendar()
    bars = batch.load_synthetic_bars(settings.data_dir, calendar)
    with get_engine().begin() as conn:
        summary = batch.ingest_bars(conn, dataset=SYNTHETIC, source=source, bars=bars, start=_date(from_), end=_date(to))
    _emit(step="ingest", **summary.__dict__)


@labels_app.command("build")
def labels_build() -> None:
    """Build up_t2_close_v1 labels from stored bars. Confirmed labels never change."""
    settings = load_settings()
    with get_engine().begin() as conn:
        counts = batch.build_label_rows(conn, dataset=settings.dataset, calendar=load_calendar())
    _emit(step="labels build", dataset=settings.dataset, **counts)


@app.command("backtest")
def backtest(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False, help="validation config YAML")],
    as_of: Annotated[str, typer.Option("--as-of", help="offset-aware ISO 8601 cutoff")],
) -> None:
    """Run the walk-forward backtest, or reuse the run with the same config, data and code."""
    cutoff = datetime.fromisoformat(as_of)
    loaded = batch.BacktestConfig.load(config)
    settings = load_settings()
    if loaded.dataset != settings.dataset:
        raise typer.BadParameter(f"config dataset {loaded.dataset} differs from DATASET={settings.dataset}")
    with get_engine().begin() as conn:
        result = batch.backtest(conn, config=loaded, as_of=cutoff, calendar=load_calendar())
    _emit(step="backtest", **result.__dict__)


if __name__ == "__main__":
    app()
