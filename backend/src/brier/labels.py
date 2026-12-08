"""Label spec `up_t2_close_v1` and the publication/schedule rules from docs/prediction-timeline.md.

    y = 1 if close(target_date) > close(base_date) else 0     (a tie is 0)

`base_date` is the latest bar usable at the prediction cutoff (see brier.features) and
`target_date` is the trading day after the prediction date D.
"""

from __future__ import annotations

from datetime import date, datetime, time

from brier.calendar import TradingCalendar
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
