"""KRX trading calendar: weekends plus the holidays listed in configs/krx_calendar.yaml."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]


class CalendarRangeError(ValueError):
    """Raised when a date falls outside the calendar's declared coverage."""


def config_dir() -> Path:
    return Path(os.environ.get("BRIER_CONFIG_DIR", REPO_ROOT / "configs"))


@dataclass(frozen=True)
class TradingCalendar:
    version: str
    first: date
    last: date
    holidays: frozenset[date]

    def _check(self, day: date) -> None:
        if not self.first <= day <= self.last:
            raise CalendarRangeError(
                f"{day} is outside calendar {self.version} coverage {self.first}..{self.last}"
            )

    def is_trading_day(self, day: date) -> bool:
        self._check(day)
        return day.weekday() < 5 and day not in self.holidays

    def next_trading_day(self, day: date) -> date:
        """The first trading day strictly after `day`."""
        candidate = day + timedelta(days=1)
        while not self.is_trading_day(candidate):
            candidate += timedelta(days=1)
        return candidate

    def prev_trading_day(self, day: date) -> date:
        """The last trading day strictly before `day`."""
        candidate = day - timedelta(days=1)
        while not self.is_trading_day(candidate):
            candidate -= timedelta(days=1)
        return candidate

    def trading_days(self, start: date, end: date) -> list[date]:
        """Trading days in the inclusive range [start, end]."""
        self._check(start)
        self._check(end)
        days, current = [], start
        while current <= end:
            if self.is_trading_day(current):
                days.append(current)
            current += timedelta(days=1)
        return days


def _as_date(value: object) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def parse_calendar(document: dict) -> TradingCalendar:
    coverage = document["coverage"]
    holidays = frozenset(_as_date(item["date"]) for item in document.get("holidays", []))
    first, last = _as_date(coverage["from"]), _as_date(coverage["to"])
    stray = sorted(day for day in holidays if not first <= day <= last)
    if stray:
        raise CalendarRangeError(f"holidays outside coverage: {stray}")
    return TradingCalendar(version=str(document["version"]), first=first, last=last, holidays=holidays)


@lru_cache(maxsize=4)
def load_calendar(path: Path | None = None) -> TradingCalendar:
    source = path or config_dir() / "krx_calendar.yaml"
    return parse_calendar(yaml.safe_load(source.read_text(encoding="utf-8")))
