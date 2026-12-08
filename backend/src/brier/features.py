"""Point-in-time input selection for predictions.

A bar is usable at a cutoff when its public time has passed. An `observed` bar must also have
been ingested by then; a `rule_assumed` (backfilled) bar is judged by its assumed public time
only, so the wall-clock time of the backfill never leaks into the past.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TypeVar

from brier.calendar import TradingCalendar
from brier.labels import AVAILABILITY_BASES, OBSERVED, default_prediction_at, target_date_for
from brier.rows import field
from brier.timeutil import require_aware

Bar = TypeVar("Bar")

DATA_NOT_AVAILABLE = "data_not_available"


def is_usable(bar: Any, *, prediction_at: datetime) -> bool:
    basis = field(bar, "availability_basis")
    if basis not in AVAILABILITY_BASES:
        raise ValueError(f"unknown availability_basis: {basis!r}")
    if require_aware(field(bar, "available_at"), "available_at") > prediction_at:
        return False
    if basis == OBSERVED:
        ingested_at = field(bar, "ingested_at")
        return ingested_at is not None and require_aware(ingested_at, "ingested_at") <= prediction_at
    return True


def select_base_bar(bars: Iterable[Bar], *, prediction_at: datetime) -> Bar | None:
    """The latest bar of one ticker usable at `prediction_at`, or None."""
    require_aware(prediction_at, "prediction_at")
    usable = [bar for bar in bars if is_usable(bar, prediction_at=prediction_at)]
    return max(usable, key=lambda bar: field(bar, "trade_date"), default=None)


@dataclass(frozen=True)
class PredictionContext:
    prediction_date: date
    prediction_at: datetime
    base_date: date
    base_close: Any
    target_date: date


@dataclass(frozen=True)
class PredictionSkip:
    prediction_date: date
    prediction_at: datetime
    reason: str
    expected_base_date: date
    latest_usable_date: date | None


def prediction_context(
    bars: Iterable[Any],
    *,
    prediction_date: date,
    calendar: TradingCalendar,
    prediction_at: datetime | None = None,
) -> PredictionContext | PredictionSkip:
    """Base and target dates for one ticker's prediction on trading day D.

    The cutoff defaults to the operational schedule (D 16:00 KST). When the latest usable bar
    is older than the expected previous trading day, the prediction is skipped with a reason
    instead of silently using stale data.
    """
    cutoff = prediction_at or default_prediction_at(prediction_date, calendar)
    require_aware(cutoff, "prediction_at")
    expected_base = calendar.prev_trading_day(prediction_date)
    base = select_base_bar(bars, prediction_at=cutoff)
    base_date = field(base, "trade_date") if base is not None else None
    if base_date is None or base_date < expected_base:
        return PredictionSkip(
            prediction_date=prediction_date,
            prediction_at=cutoff,
            reason=DATA_NOT_AVAILABLE,
            expected_base_date=expected_base,
            latest_usable_date=base_date,
        )
    return PredictionContext(
        prediction_date=prediction_date,
        prediction_at=cutoff,
        base_date=base_date,
        base_close=field(base, "close"),
        target_date=target_date_for(prediction_date, calendar),
    )
