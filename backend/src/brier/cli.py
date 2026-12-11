"""`brier` command line. Each batch step runs on its own and is safe to repeat."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

import httpx
import typer

from brier import batch
from brier.calendar import REPO_ROOT, load_calendar
from brier.db import get_engine
from brier.settings import FSC, SYNTHETIC, load_settings
from brier.sources import fsc, synthetic
from brier.validation import versioning

app = typer.Typer(help="Brier batch: synthetic data, ingest, labels and walk-forward backtests.", no_args_is_help=True)
calendar_app = typer.Typer(help="Trading calendar.", no_args_is_help=True)
synth_app = typer.Typer(help="Synthetic data.", no_args_is_help=True)
labels_app = typer.Typer(help="Labels.", no_args_is_help=True)
fsc_app = typer.Typer(help="FSC 주식시세정보 (local only; needs FSC_API_KEY).", no_args_is_help=True)
app.add_typer(calendar_app, name="calendar")
app.add_typer(synth_app, name="synth")
app.add_typer(labels_app, name="labels")
app.add_typer(fsc_app, name="fsc")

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


def _require_local_fsc() -> None:
    settings = load_settings()
    if settings.public_demo:
        raise typer.BadParameter("PUBLIC_DEMO=1 serves synthetic data only; real FSC data stays local")
    if settings.dataset != FSC:
        raise typer.BadParameter(f"DATASET={settings.dataset}; set DATASET=fsc for real data")


@app.command("ingest")
def ingest(
    source: Annotated[str, typer.Option(help="synthetic or fsc")],
    from_: Annotated[str, typer.Option("--from", help="YYYY-MM-DD")],
    to: DateOption,
    ticker: Annotated[str | None, typer.Option(help="6-digit short code (fsc only)")] = None,
) -> None:
    """Upsert bars into daily_prices. Re-ingesting keeps each bar's first ingest time."""
    settings = load_settings()
    calendar = load_calendar()
    start, end = _date(from_), _date(to)
    if source == SYNTHETIC:
        if settings.dataset != SYNTHETIC:
            raise typer.BadParameter(f"DATASET={settings.dataset} does not match --source {source}")
        bars = batch.load_synthetic_bars(settings.data_dir, calendar)
    elif source == FSC:
        _require_local_fsc()
        if not ticker:
            raise typer.BadParameter("--ticker is required for --source fsc", param_hint="--ticker")
        key = fsc.service_key()
        ingested_at = fsc.now_kst()
        bars, pages = [], 0
        with httpx.Client() as client:
            for page in fsc.fetch_range(client, key=key, ticker=ticker, begin=start, end_exclusive=fsc.end_exclusive(end)):
                fsc.save_raw(page, fsc.raw_path(settings.data_dir, ticker, start, fsc.end_exclusive(end), page.number))
                bars += fsc.parse_items(page.items, ticker=ticker, calendar=calendar, ingested_at=ingested_at)
                pages += 1
        _emit(step="fsc fetch", ticker=ticker, pages=pages, bars=len(bars))
    else:
        raise typer.BadParameter("--source must be synthetic or fsc", param_hint="--source")
    with get_engine().begin() as conn:
        summary = batch.ingest_bars(conn, dataset=settings.dataset, source=source, bars=bars, start=start, end=end)
    _emit(step="ingest", **summary.__dict__)


@fsc_app.command("probe")
def fsc_probe(
    ticker: Annotated[str, typer.Option(help="6-digit short code")],
    from_: Annotated[str, typer.Option("--from", help="YYYY-MM-DD")],
    to: DateOption,
) -> None:
    """One authenticated page: result code, counts, field names and date span (no prices printed)."""
    _require_local_fsc()
    start, end = _date(from_), _date(to)
    with httpx.Client() as client:
        page = fsc.fetch_page(
            client, key=fsc.service_key(), ticker=ticker, begin=start, end_exclusive=fsc.end_exclusive(end), page=1
        )
    dates = sorted(item.get("basDt", "") for item in page.items)
    _emit(
        step="fsc probe", endpoint=fsc.endpoint(), ticker=ticker, total_count=page.total_count,
        items=len(page.items), fields=sorted({field for item in page.items for field in item}),
        codes=sorted({item.get("srtnCd") for item in page.items}),
        first_bas_dt=dates[0] if dates else None, last_bas_dt=dates[-1] if dates else None,
    )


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
    if settings.public_demo:
        sha = versioning.code_git_sha(REPO_ROOT)
        if not versioning.is_releasable(sha):
            raise typer.BadParameter(f"PUBLIC_DEMO=1 publishes runs from a clean commit only; code state is {sha}")
    with get_engine().begin() as conn:
        result = batch.backtest(conn, config=loaded, as_of=cutoff, calendar=load_calendar())
    _emit(step="backtest", **result.__dict__)


if __name__ == "__main__":
    app()
