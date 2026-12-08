"""Label spec `up_t2_close_v1` and the publication/schedule rules from docs/prediction-timeline.md.

    y = 1 if close(target_date) > close(base_date) else 0     (a tie is 0)

`base_date` is the latest bar usable at the prediction cutoff (see brier.features) and
`target_date` is the trading day after the prediction date D.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from brier.calendar import TradingCalendar
from brier.rows import field
from brier.timeutil import kst_at

LABEL_SPEC_VERSION = "up_t2_close_v1"

# FSC publishes a trade date's bar after 13:00 KST on the next trading day.
PUBLICATION_TIME = time(13, 0)
# Operational predictions run at 16:00 KST on trading day D.
PREDICTION_TIME = time(16, 0)

RULE_ASSUMED = "rule_assumed"
OBSERVED = "observed"
AVAILABILITY_BASES = frozenset({RULE_ASSUMED, OBSERVED})


def assumed_available_at(trade_date: date, calendar: TradingCalendar) -> datetime:
    """Rule-based public time of a bar: next trading day 13:00 KST (`rule_assumed`)."""
    return kst_at(calendar.next_trading_day(trade_date), PUBLICATION_TIME)


def default_prediction_at(prediction_date: date, calendar: TradingCalendar) -> datetime:
    """The scheduled cutoff for an operational prediction on trading day D: D 16:00 KST."""
    if not calendar.is_trading_day(prediction_date):
        raise ValueError(f"{prediction_date} is not a trading day; no prediction is scheduled")
    return kst_at(prediction_date, PREDICTION_TIME)


def target_date_for(prediction_date: date, calendar: TradingCalendar) -> date:
    """The label's target trading day: the trading day after D."""
    return calendar.next_trading_day(prediction_date)


def label_available_at(target_date: date, calendar: TradingCalendar) -> datetime:
    """Rule-based public time of the target bar, i.e. when the label can first be known."""
    return assumed_available_at(target_date, calendar)


def label_up(base_close: float | int, target_close: float | int) -> int:
    """1 if the target close is strictly above the base close; a tie is 0."""
    return 1 if target_close > base_close else 0


# The label batch records a label shortly after the target bar is both public and ingested.
# Synthetic runs use this fixed simulated delay instead of wall-clock time (decision D-d).
CONFIRMATION_DELAY = timedelta(minutes=2)

PENDING = "pending"
CONFIRMED = "confirmed"
VOID_MISSING = "void_missing"


def build_labels(bars: Sequence[Any], calendar: TradingCalendar) -> list[dict]:
    """Labels for one ticker's bars: one per prediction date D whose base bar (prev(D)) exists.

    The target is next(D). A target bar that exists confirms the label; one beyond the last
    bar has not arrived yet (pending); one missing inside the range voids the label.
    """
    if not bars:
        return []
    by_date = {field(bar, "trade_date"): bar for bar in bars}
    last_date = max(by_date)
    labels: list[dict] = []
    prediction_date = calendar.next_trading_day(min(by_date))
    final_date = calendar.next_trading_day(last_date)
    while prediction_date <= final_date:
        base = by_date.get(calendar.prev_trading_day(prediction_date))
        target_date = target_date_for(prediction_date, calendar)
        if base is not None:
            labels.append(_label(base, by_date.get(target_date), target_date, last_date, calendar))
        prediction_date = calendar.next_trading_day(prediction_date)
    return labels


def _label(base: Any, target: Any, target_date: date, last_date: date, calendar: TradingCalendar) -> dict:
    row = {
        "ticker_code": field(base, "ticker_code"),
        "base_date": field(base, "trade_date"),
        "target_date": target_date,
        "label_spec_version": LABEL_SPEC_VERSION,
        "base_close": field(base, "close"),
    }
    if target is None:
        return row | {
            "target_close": None,
            "y": None,
            "status": PENDING if target_date > last_date else VOID_MISSING,
            "availability_basis": field(base, "availability_basis"),
            "label_available_at": label_available_at(target_date, calendar),
            "target_ingested_at": None,
            "confirmed_at": None,
        }
    available_at, ingested_at = field(target, "available_at"), field(target, "ingested_at")
    return row | {
        "target_close": field(target, "close"),
        "y": label_up(field(base, "close"), field(target, "close")),
        "status": CONFIRMED,
        "availability_basis": field(target, "availability_basis"),
        "label_available_at": available_at,
        "target_ingested_at": ingested_at,
        "confirmed_at": max(available_at, ingested_at) + CONFIRMATION_DELAY,
    }
