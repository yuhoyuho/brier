from datetime import date, datetime

import pytest


def kst(value):
    return datetime.fromisoformat(f"{value}+09:00")


@pytest.fixture(scope="module")
def calendar():
    from brier.calendar import load_calendar

    return load_calendar()


@pytest.mark.parametrize(
    ("day", "trading"),
    [
        (date(2026, 12, 4), True),
        (date(2026, 12, 5), False),  # Saturday
        (date(2024, 2, 9), False),  # Seollal
        (date(2024, 12, 31), False),  # year-end close
        (date(2025, 3, 3), False),  # substitute holiday
    ],
)
def test_trading_day_rules(calendar, day, trading):
    assert calendar.is_trading_day(day) is trading


@pytest.mark.parametrize(
    ("day", "next_day", "prev_day"),
    [
        (date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 3)),
        (date(2026, 12, 24), date(2026, 12, 28), date(2026, 12, 23)),
        (date(2025, 2, 28), date(2025, 3, 4), date(2025, 2, 27)),
    ],
)
def test_trading_day_navigation(calendar, day, next_day, prev_day):
    assert calendar.next_trading_day(day) == next_day
    assert calendar.prev_trading_day(day) == prev_day


def test_dates_outside_coverage_are_rejected(calendar):
    from brier.calendar import CalendarRangeError

    with pytest.raises(CalendarRangeError):
        calendar.is_trading_day(date(2027, 1, 4))


def test_publication_and_schedule_rules(calendar):
    from brier.labels import (
        assumed_available_at,
        default_prediction_at,
        label_available_at,
        target_date_for,
    )

    # Friday's bar is public on Monday 13:00; a holiday pushes it past the weekend.
    assert assumed_available_at(date(2026, 12, 4), calendar) == kst("2026-12-07T13:00:00")
    assert assumed_available_at(date(2026, 12, 24), calendar) == kst("2026-12-28T13:00:00")
    # The Friday prediction targets Monday; its label is knowable on Tuesday 13:00.
    assert target_date_for(date(2026, 12, 4), calendar) == date(2026, 12, 7)
    assert label_available_at(date(2026, 12, 7), calendar) == kst("2026-12-08T13:00:00")
    assert default_prediction_at(date(2026, 12, 7), calendar) == kst("2026-12-07T16:00:00")
    with pytest.raises(ValueError, match="not a trading day"):
        default_prediction_at(date(2026, 12, 25), calendar)


@pytest.mark.parametrize(("base", "target", "y"), [(100, 101, 1), (100, 100, 0), (100, 99, 0)])
def test_label_is_strict_up_and_tie_is_zero(base, target, y):
    from brier.labels import LABEL_SPEC_VERSION, label_up

    assert LABEL_SPEC_VERSION == "up_t2_close_v1"
    assert label_up(base, target) == y
