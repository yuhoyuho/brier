"""Time helpers. Every cutoff is an offset-aware instant; trading dates are KST calendar dates."""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def require_aware(value: datetime, name: str) -> datetime:
    """Reject naive datetimes so no cutoff is silently read in the host time zone."""
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must carry a UTC offset: {value!r}")
    return value


def kst_at(day: date, clock: time) -> datetime:
    """The instant `clock` on trading date `day` in Asia/Seoul."""
    return datetime.combine(day, clock, tzinfo=KST)
