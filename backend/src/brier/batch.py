"""Batch steps that write to PostgreSQL. Every step is idempotent so a replay changes nothing.

* calendar sync  -> trading_calendar (upsert by date)
* ingest         -> tickers, daily_prices (first ingest time kept; corrections become revisions)
* labels build   -> labels (confirmed labels are immutable)
* backtest       -> runs, run_models, predictions, prediction_skips (same identity -> same run)
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml
from sqlalchemy import Connection, text

from brier.calendar import REPO_ROOT, TradingCalendar
from brier.features import PredictionSkip, prediction_context
from brier.labels import LABEL_SPEC_VERSION, build_labels, default_prediction_at
from brier.models.baseline import INSUFFICIENT_HISTORY, MODEL_KEY, BaselineSpec, baseline_forecast
from brier.sources import synthetic
from brier.timeutil import KST, require_aware
from brier.validation import versioning


def _now() -> datetime:
    # Bookkeeping only (ingest_runs, runs.finished_at); never used for point-in-time decisions.
    return datetime.now(KST)


# --- calendar -----------------------------------------------------------------------------


def sync_calendar(conn: Connection, calendar: TradingCalendar) -> int:
    rows = [
        {
            "cal_date": calendar.first + timedelta(days=offset),
            "is_trading_day": calendar.is_trading_day(calendar.first + timedelta(days=offset)),
            "version": calendar.version,
        }
        for offset in range((calendar.last - calendar.first).days + 1)
    ]
    conn.execute(
        text(
            """
            INSERT INTO trading_calendar (cal_date, is_trading_day, source, calendar_version)
            VALUES (:cal_date, :is_trading_day, 'yaml', :version)
            ON CONFLICT (cal_date) DO UPDATE
               SET is_trading_day = EXCLUDED.is_trading_day,
                   calendar_version = EXCLUDED.calendar_version
            """
        ),
        rows,
    )
    return len(rows)


# --- ingest -------------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestSummary:
    ingest_run_id: str
    inserted: int
    updated: int
    unchanged: int


def ingest_bars(conn: Connection, *, dataset: str, source: str, bars: list, start: date, end: date) -> IngestSummary:
    run_id = uuid.uuid4()
    conn.execute(
        text(
            """
            INSERT INTO ingest_runs (id, dataset, source, requested_from, requested_to, started_at, status)
            VALUES (:id, :dataset, :source, :start, :end, :started_at, 'running')
            """
        ),
        {"id": run_id, "dataset": dataset, "source": source, "start": start, "end": end, "started_at": _now()},
    )
    selected = [bar for bar in bars if start <= bar.trade_date <= end]
    keys = [(bar.ticker_code, bar.trade_date) for bar in selected]
    if len(keys) != len(set(keys)):
        raise ValueError("source returned more than one bar for the same ticker and trade date")
    names = {bar.ticker_code: bar.name for bar in selected}
    if names:
        conn.execute(
            text(
                """
                INSERT INTO tickers (dataset, ticker_code, name, market)
                VALUES (:dataset, :code, :name, :market)
                ON CONFLICT (dataset, ticker_code) DO UPDATE SET name = EXCLUDED.name
                """
            ),
            [{"dataset": dataset, "code": code, "name": name, "market": synthetic.MARKET} for code, name in sorted(names.items())],
        )
    existing = {
        (row.ticker_code, row.trade_date): row
        for row in conn.execute(
            text(
                """
                SELECT ticker_code, trade_date, payload_hash, revision, open, high, low, close, volume, ingested_at
                FROM daily_prices WHERE dataset = :dataset AND trade_date BETWEEN :start AND :end
                """
            ),
            {"dataset": dataset, "start": start, "end": end},
        )
    }
    inserts, updates, revisions, unchanged = [], [], [], 0
    for bar in selected:
        values = {
            "dataset": dataset, "code": bar.ticker_code, "trade_date": bar.trade_date,
            "open": bar.open, "high": bar.high, "low": bar.low, "close": bar.close,
            "volume": bar.volume, "listed_shares": bar.listed_shares,
            "available_at": bar.available_at, "basis": bar.availability_basis,
            "ingested_at": bar.ingested_at, "ingest_run_id": run_id, "payload_hash": bar.payload_hash,
        }
        current = existing.get((bar.ticker_code, bar.trade_date))
        if current is None:
            inserts.append(values)
        elif current.payload_hash == bar.payload_hash:
            unchanged += 1  # keep the recorded first ingest time
        else:
            revisions.append({
                "dataset": dataset, "code": bar.ticker_code, "trade_date": bar.trade_date,
                "revision": current.revision, "open": current.open, "high": current.high,
                "low": current.low, "close": current.close, "volume": current.volume,
                "payload_hash": current.payload_hash, "ingested_at": current.ingested_at,
                "replaced_at": bar.ingested_at,
            })
            updates.append(values | {"revision": current.revision + 1})
    if inserts:
        conn.execute(
            text(
                """
                INSERT INTO daily_prices (dataset, ticker_code, trade_date, open, high, low, close, volume,
                    listed_shares, available_at, availability_basis, ingested_at, ingest_run_id, payload_hash)
                VALUES (:dataset, :code, :trade_date, :open, :high, :low, :close, :volume,
                    :listed_shares, :available_at, :basis, :ingested_at, :ingest_run_id, :payload_hash)
                """
            ),
            inserts,
        )
    if revisions:
        conn.execute(
            text(
                """
                INSERT INTO daily_price_revisions (dataset, ticker_code, trade_date, revision, open, high, low,
                    close, volume, payload_hash, ingested_at, replaced_at)
                VALUES (:dataset, :code, :trade_date, :revision, :open, :high, :low,
                    :close, :volume, :payload_hash, :ingested_at, :replaced_at)
                """
            ),
            revisions,
        )
        # A corrected value is usable only from the time this version was ingested.
        conn.execute(
            text(
                """
                UPDATE daily_prices SET open = :open, high = :high, low = :low, close = :close,
                    volume = :volume, listed_shares = :listed_shares, ingested_at = :ingested_at,
                    ingest_run_id = :ingest_run_id, payload_hash = :payload_hash, revision = :revision
                WHERE dataset = :dataset AND ticker_code = :code AND trade_date = :trade_date
                """
            ),
            updates,
        )
    conn.execute(
        text(
            """
            UPDATE ingest_runs SET status = 'ok', finished_at = :finished_at,
                inserted = :inserted, updated = :updated, unchanged = :unchanged
            WHERE id = :id
            """
        ),
        {"id": run_id, "finished_at": _now(), "inserted": len(inserts), "updated": len(updates), "unchanged": unchanged},
    )
    return IngestSummary(str(run_id), len(inserts), len(updates), unchanged)


def load_synthetic_bars(data_dir: Path, calendar: TradingCalendar) -> list:
    path = synthetic.data_file(data_dir)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run `brier synth generate` first")
    return synthetic.parse_bars(json.loads(path.read_text(encoding="utf-8")), calendar)


# --- labels -------------------------------------------------------------------------------


def _price_rows(conn: Connection, dataset: str, as_of: datetime | None = None) -> list:
    """Bars as stored; with `as_of`, only those usable at that cutoff (point-in-time snapshot)."""
    query = """
        SELECT ticker_code, trade_date, open, high, low, close, volume, revision,
               available_at, availability_basis, ingested_at
        FROM daily_prices WHERE dataset = :dataset
    """
    params: dict = {"dataset": dataset}
    if as_of is not None:
        query += """
          AND available_at <= :as_of
          AND (availability_basis = 'rule_assumed' OR ingested_at <= :as_of)
        """
        params["as_of"] = as_of
    return list(conn.execute(text(query + " ORDER BY ticker_code, trade_date"), params).mappings())


def build_label_rows(conn: Connection, *, dataset: str, calendar: TradingCalendar) -> dict[str, int]:
    by_ticker: dict[str, list] = defaultdict(list)
    for row in _price_rows(conn, dataset):
        by_ticker[row["ticker_code"]].append(row)
    labels = [
        label | {"dataset": dataset}
        for code in sorted(by_ticker)
        for label in build_labels(by_ticker[code], calendar)
    ]
    if labels:
        conn.execute(
            text(
                """
                INSERT INTO labels (dataset, ticker_code, base_date, target_date, label_spec_version,
                    base_close, target_close, y, status, availability_basis, label_available_at,
                    target_ingested_at, confirmed_at)
                VALUES (:dataset, :ticker_code, :base_date, :target_date, :label_spec_version,
                    :base_close, :target_close, :y, :status, :availability_basis, :label_available_at,
                    :target_ingested_at, :confirmed_at)
                ON CONFLICT (dataset, ticker_code, base_date, target_date, label_spec_version) DO UPDATE
                   SET target_close = EXCLUDED.target_close, y = EXCLUDED.y, status = EXCLUDED.status,
                       availability_basis = EXCLUDED.availability_basis,
                       label_available_at = EXCLUDED.label_available_at,
                       target_ingested_at = EXCLUDED.target_ingested_at,
                       confirmed_at = EXCLUDED.confirmed_at
                 WHERE labels.status <> 'confirmed'
                """
            ),
            labels,
        )
    counts: dict[str, int] = defaultdict(int)
    for label in labels:
        counts[label["status"]] += 1
    return dict(sorted(counts.items()))


# --- backtest -----------------------------------------------------------------------------


@dataclass(frozen=True)
class BacktestConfig:
    raw: dict
    text: str
    name: str
    dataset: str
    label_spec_version: str
    baseline: BaselineSpec
    tuning_from: date
    tuning_to: date
    eval_from: date
    eval_to: date

    @classmethod
    def load(cls, path: Path) -> BacktestConfig:
        source = path.read_text(encoding="utf-8")
        raw = yaml.safe_load(source)
        models = raw["models"]
        if set(models) != {MODEL_KEY}:
            raise ValueError(f"only the baseline model is supported so far, got {sorted(models)}")
        if raw["label_spec_version"] != LABEL_SPEC_VERSION:
            raise ValueError(f"unsupported label spec {raw['label_spec_version']!r}")
        periods = raw["periods"]
        return cls(
            raw=raw,
            text=source,
            name=str(raw["name"]),
            dataset=str(raw["dataset"]),
            label_spec_version=raw["label_spec_version"],
            baseline=BaselineSpec(window=int(models[MODEL_KEY]["window"]), min_history=int(models[MODEL_KEY]["min_history"])),
            tuning_from=periods["tuning"]["from"],
            tuning_to=periods["tuning"]["to"],
            eval_from=periods["evaluation"]["from"],
            eval_to=periods["evaluation"]["to"],
        )


@dataclass(frozen=True)
class BacktestResult:
    run_id: str
    reused: bool
    predictions: int
    skips: int


def backtest(conn: Connection, *, config: BacktestConfig, as_of: datetime, calendar: TradingCalendar) -> BacktestResult:
    require_aware(as_of, "as_of")
    dataset = config.dataset
    # Serialise backtests per dataset so publishing never races (released at commit).
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('brier.backtest:' || :dataset))"), {"dataset": dataset})
    bars = _price_rows(conn, dataset, as_of)
    # Labels known at the cutoff (decision D-a) feed the baseline, so they are part of the input.
    known_labels = conn.execute(
        text(
            """
            SELECT ticker_code, base_date, target_date, y, availability_basis,
                   label_available_at, target_ingested_at, confirmed_at
            FROM labels
            WHERE dataset = :dataset AND label_spec_version = :spec AND status = 'confirmed'
              AND label_available_at <= :as_of
              AND (availability_basis = 'rule_assumed'
                   OR (target_ingested_at <= :as_of AND confirmed_at <= :as_of))
            """
        ),
        {"dataset": dataset, "spec": config.label_spec_version, "as_of": as_of},
    ).all()
    identity = {
        "dataset": dataset,
        "config_hash": versioning.config_hash(config.raw),
        "data_hash": versioning.data_hash(
            (
                (dataset, b["ticker_code"], b["trade_date"], b["open"], b["high"], b["low"], b["close"],
                 b["volume"], b["revision"], b["available_at"], b["availability_basis"], b["ingested_at"])
                for b in bars
            ),
            calendar_version=calendar.version,
            extra=[("label",) + tuple(row) for row in known_labels] + [("as_of", as_of)],
        ),
        "code_git_sha": versioning.code_git_sha(REPO_ROOT),
    }
    run_id = versioning.walkforward_run_id(**identity)
    status = conn.execute(text("SELECT status FROM runs WHERE id = :id"), {"id": run_id}).scalar()
    if status == "succeeded":
        _publish(conn, dataset, run_id)
        return BacktestResult(str(run_id), True, 0, 0)
    if status is not None:
        conn.execute(text("DELETE FROM runs WHERE id = :id"), {"id": run_id})

    conn.execute(
        text(
            """
            INSERT INTO runs (id, run_version, kind, dataset, config_yaml, config_hash, label_spec_version,
                feature_set_version, code_git_sha, data_cutoff_at, data_hash, eval_as_of,
                tuning_from, tuning_to, eval_from, eval_to, status)
            VALUES (:id, :run_version, 'walkforward', :dataset, :config_yaml, :config_hash, :label_spec_version,
                NULL, :code_git_sha, :as_of, :data_hash, :as_of,
                :tuning_from, :tuning_to, :eval_from, :eval_to, 'running')
            """
        ),
        identity | {
            "id": run_id,
            "run_version": f"{config.name}#{identity['config_hash'].removeprefix('sha256:')[:8]}",
            "config_yaml": config.text,
            "label_spec_version": config.label_spec_version,
            "as_of": as_of,
            "tuning_from": config.tuning_from, "tuning_to": config.tuning_to,
            "eval_from": config.eval_from, "eval_to": config.eval_to,
        },
    )
    conn.execute(
        text("INSERT INTO run_models (run_id, model_key, model_version) VALUES (:id, :key, :version)"),
        {"id": run_id, "key": MODEL_KEY, "version": config.baseline.model_version},
    )

    bars_by_ticker: dict[str, list] = defaultdict(list)
    for bar in bars:
        bars_by_ticker[bar["ticker_code"]].append(bar)
    labels_by_ticker: dict[str, list] = defaultdict(list)
    for row in conn.execute(
        text(
            """
            SELECT ticker_code, target_date, y, status, availability_basis,
                   label_available_at, target_ingested_at, confirmed_at
            FROM labels WHERE dataset = :dataset AND label_spec_version = :spec
            ORDER BY ticker_code, target_date
            """
        ),
        {"dataset": dataset, "spec": config.label_spec_version},
    ).mappings():
        labels_by_ticker[row["ticker_code"]].append(row)

    predictions, skips = [], []
    for day in calendar.trading_days(config.tuning_from, config.eval_to):
        prediction_at = default_prediction_at(day, calendar)
        if prediction_at > as_of:
            break
        role = "evaluation" if day >= config.eval_from else "tuning"
        for code in sorted(bars_by_ticker):
            context = prediction_context(bars_by_ticker[code], prediction_date=day, calendar=calendar)
            if isinstance(context, PredictionSkip):
                skips.append({"code": code, "day": day, "reason": context.reason})
                continue
            forecast = baseline_forecast(labels_by_ticker[code], at=prediction_at, spec=config.baseline)
            if forecast.p_up is None:
                skips.append({"code": code, "day": day, "reason": INSUFFICIENT_HISTORY})
                continue
            predictions.append({
                "code": code, "day": day, "prediction_at": prediction_at,
                "base_date": context.base_date, "base_close": context.base_close,
                "target_date": context.target_date, "p_up": forecast.p_up, "role": role,
            })
    common = {"id": run_id, "key": MODEL_KEY, "dataset": dataset}
    if predictions:
        conn.execute(
            text(
                """
                INSERT INTO predictions (run_id, model_key, dataset, ticker_code, prediction_date, prediction_at,
                    base_date, base_close, target_date, p_up, period_role)
                VALUES (:id, :key, :dataset, :code, :day, :prediction_at,
                    :base_date, :base_close, :target_date, :p_up, :role)
                """
            ),
            [common | row for row in predictions],
        )
    if skips:
        conn.execute(
            text(
                """
                INSERT INTO prediction_skips (run_id, model_key, ticker_code, prediction_date, reason)
                VALUES (:id, :key, :code, :day, :reason)
                """
            ),
            [common | row for row in skips],
        )
    conn.execute(
        text("UPDATE runs SET status = 'succeeded', finished_at = :now WHERE id = :id"),
        {"id": run_id, "now": _now()},
    )
    _publish(conn, dataset, run_id)
    return BacktestResult(str(run_id), False, len(predictions), len(skips))


def _publish(conn: Connection, dataset: str, run_id: uuid.UUID) -> None:
    """The latest backtest command's run becomes the dataset's published run."""
    conn.execute(
        text("UPDATE runs SET is_published = false WHERE dataset = :dataset AND is_published AND id <> :id"),
        {"dataset": dataset, "id": run_id},
    )
    conn.execute(text("UPDATE runs SET is_published = true WHERE id = :id"), {"id": run_id})
