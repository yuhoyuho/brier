from datetime import date, datetime

import pytest


def kst(value):
    return datetime.fromisoformat(f"{value}+09:00")


@pytest.mark.parametrize(
    ("cutoff", "expected_date"),
    [
        ("2026-12-07T13:00:00", date(2026, 12, 3)),
        ("2026-12-07T13:09:59", date(2026, 12, 3)),
        ("2026-12-07T13:10:00", date(2026, 12, 4)),
        ("2026-12-07T16:00:00", date(2026, 12, 4)),
    ],
)
def test_observed_base_bar_waits_for_first_ingest(cutoff, expected_date):
    from brier.features import select_base_bar

    thursday = {
        "trade_date": date(2026, 12, 3),
        "close": 100,
        "available_at": kst("2026-12-04T13:00:00"),
        "ingested_at": kst("2026-12-04T13:05:00"),
        "availability_basis": "observed",
    }
    friday = {
        "trade_date": date(2026, 12, 4),
        "close": 110,
        "available_at": kst("2026-12-07T13:00:00"),
        "ingested_at": kst("2026-12-07T13:10:00"),
        "availability_basis": "observed",
    }

    result = select_base_bar([friday, thursday], prediction_at=kst(cutoff))
    assert result == (thursday if expected_date == thursday["trade_date"] else friday)


def test_backfill_uses_assumed_public_time():
    from brier.features import select_base_bar

    friday = {
        "trade_date": date(2026, 12, 4),
        "close": 110,
        "available_at": kst("2026-12-07T13:00:00"),
        "ingested_at": kst("2026-12-11T17:00:00"),
        "availability_basis": "rule_assumed",
    }
    assert select_base_bar([friday], prediction_at=kst("2026-12-07T12:59:59")) is None
    assert select_base_bar([friday], prediction_at=kst("2026-12-07T13:00:00")) == friday


def _observed_bars(friday_ingested_at):
    thursday = {
        "trade_date": date(2026, 12, 3),
        "close": 100,
        "available_at": kst("2026-12-04T13:00:00"),
        "ingested_at": kst("2026-12-04T13:05:00"),
        "availability_basis": "observed",
    }
    friday = {
        "trade_date": date(2026, 12, 4),
        "close": 110,
        "available_at": kst("2026-12-07T13:00:00"),
        "ingested_at": kst(friday_ingested_at),
        "availability_basis": "observed",
    }
    return [thursday, friday]


@pytest.mark.parametrize(
    ("prediction_date", "base_date", "base_close", "target_date"),
    [
        (date(2026, 12, 4), date(2026, 12, 3), 100, date(2026, 12, 7)),
        (date(2026, 12, 7), date(2026, 12, 4), 110, date(2026, 12, 8)),
    ],
)
def test_operational_prediction_defaults_to_1600(prediction_date, base_date, base_close, target_date):
    from brier.calendar import load_calendar
    from brier.features import PredictionContext, prediction_context

    context = prediction_context(
        _observed_bars("2026-12-07T13:10:00"),
        prediction_date=prediction_date,
        calendar=load_calendar(),
    )
    assert context == PredictionContext(
        prediction_date=prediction_date,
        prediction_at=kst(f"{prediction_date}T16:00:00"),
        base_date=base_date,
        base_close=base_close,
        target_date=target_date,
    )


def test_operational_prediction_skips_when_friday_bar_arrives_after_1600():
    from brier.calendar import load_calendar
    from brier.features import PredictionSkip, prediction_context

    skip = prediction_context(
        _observed_bars("2026-12-07T16:30:00"),
        prediction_date=date(2026, 12, 7),
        calendar=load_calendar(),
    )
    assert isinstance(skip, PredictionSkip)
    assert skip.reason == "data_not_available"
    assert skip.expected_base_date == date(2026, 12, 4)
    assert skip.latest_usable_date == date(2026, 12, 3)


def test_naive_cutoff_is_rejected():
    from brier.features import select_base_bar

    with pytest.raises(ValueError, match="UTC offset"):
        select_base_bar(_observed_bars("2026-12-07T13:10:00"), prediction_at=datetime(2026, 12, 7, 16))
