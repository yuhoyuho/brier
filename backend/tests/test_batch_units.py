"""Pure batch logic: label construction, baseline forecast, synthetic determinism, run identity."""

from datetime import date, datetime, timedelta

import pytest

from brier.calendar import load_calendar
from brier.labels import build_labels
from brier.models.baseline import BaselineSpec, baseline_forecast
from brier.sources import synthetic
from brier.timeutil import KST
from brier.validation import versioning


def kst(value):
    return datetime.fromisoformat(value).replace(tzinfo=KST)


@pytest.fixture(scope="module")
def calendar():
    return load_calendar()


def bar(day, close, *, ingested="13:05"):
    trade_date = date.fromisoformat(day)
    return {
        "ticker_code": "SYN001",
        "trade_date": trade_date,
        "close": close,
        "availability_basis": "observed",
        "available_at": kst(f"{day}T13:00"),  # simplified; build_labels copies whatever the bar says
        "ingested_at": kst(f"{day}T{ingested}"),
    }


def test_labels_confirm_void_and_pend(calendar):
    # 2024-01-05 is missing inside the range; 2024-01-08 is the last bar.
    bars = [bar("2024-01-02", 100), bar("2024-01-03", 101), bar("2024-01-04", 101, ingested="16:30"), bar("2024-01-08", 99)]
    labels = {(row["base_date"].isoformat(), row["target_date"].isoformat()): row for row in build_labels(bars, calendar)}

    assert set(labels) == {
        ("2024-01-02", "2024-01-04"),
        ("2024-01-03", "2024-01-05"),
        ("2024-01-04", "2024-01-08"),
        ("2024-01-08", "2024-01-10"),
    }
    late = labels[("2024-01-02", "2024-01-04")]
    assert (late["status"], late["y"]) == ("confirmed", 1)
    # Confirmation follows the later of publication and first ingest.
    assert late["confirmed_at"] == kst("2024-01-04T16:32")
    assert labels[("2024-01-03", "2024-01-05")]["status"] == "void_missing"
    assert labels[("2024-01-04", "2024-01-08")]["y"] == 0
    pending = labels[("2024-01-08", "2024-01-10")]
    assert (pending["status"], pending["y"], pending["confirmed_at"]) == ("pending", None, None)
    assert pending["label_available_at"] == kst("2024-01-11T13:00")


def test_tie_is_not_up(calendar):
    (label,) = [row for row in build_labels([bar("2024-01-02", 100), bar("2024-01-04", 100)], calendar)
                if row["status"] == "confirmed"]
    assert label["y"] == 0


def _history(n, *, ups, start=date(2023, 1, 2)):
    rows = []
    for index in range(n):
        target = start + timedelta(days=index)
        known = kst(f"{target.isoformat()}T13:02")
        rows.append({
            "target_date": target, "y": 1 if index < ups else 0, "status": "confirmed",
            "availability_basis": "observed", "label_available_at": known,
            "target_ingested_at": known, "confirmed_at": known,
        })
    return rows


def test_baseline_is_laplace_smoothed_and_point_in_time():
    rows = _history(30, ups=12)
    spec = BaselineSpec(window=60, min_history=20)

    at_end = baseline_forecast(rows, at=kst("2023-03-01T16:00"), spec=spec)
    assert (at_end.n_history, at_end.p_up) == (30, pytest.approx(13 / 32))

    # Only labels confirmed by the cutoff count: 20 rows are known at 2023-01-21 16:00.
    early = baseline_forecast(rows, at=kst("2023-01-21T16:00"), spec=spec)
    assert (early.n_history, early.p_up) == (20, pytest.approx(13 / 22))

    too_early = baseline_forecast(rows, at=kst("2023-01-20T16:00"), spec=spec)
    assert (too_early.n_history, too_early.p_up) == (19, None)


def test_baseline_window_keeps_latest_targets():
    rows = _history(80, ups=40)  # the first 40 are ups, so the latest 60 hold 20 ups
    forecast = baseline_forecast(rows, at=kst("2023-12-31T16:00"), spec=BaselineSpec(window=60, min_history=20))
    assert (forecast.n_history, forecast.p_up) == (60, pytest.approx(21 / 62))


def test_synthetic_generation_is_deterministic(calendar, tmp_path):
    first = synthetic.generate(42, 3, date(2023, 1, 2), date(2023, 12, 28), calendar)
    again = synthetic.generate(42, 3, date(2023, 1, 2), date(2023, 12, 28), calendar)
    other = synthetic.generate(7, 3, date(2023, 1, 2), date(2023, 12, 28), calendar)
    assert synthetic.write_document(first, tmp_path / "a.json") == synthetic.write_document(again, tmp_path / "b.json")
    assert synthetic.write_document(other, tmp_path / "c.json") != synthetic.write_document(first, tmp_path / "a.json")

    bars = synthetic.parse_bars(first, calendar)
    assert len(bars) == 3 * len(calendar.trading_days(date(2023, 1, 2), date(2023, 12, 28)))
    assert all(b.low <= min(b.open, b.close) and b.high >= max(b.open, b.close) for b in bars)
    assert all(b.ingested_at > b.available_at for b in bars)
    # Some bars arrive after the 16:00 cutoff of the publication day.
    assert any(b.ingested_at.astimezone(KST).hour >= 16 for b in bars)


def test_run_identity_is_content_based():
    config_a = {"name": "x", "models": {"baseline": {"window": 60}}, "periods": {"from": date(2024, 1, 2)}}
    config_b = {"periods": {"from": date(2024, 1, 2)}, "models": {"baseline": {"window": 60}}, "name": "x"}
    assert versioning.config_hash(config_a) == versioning.config_hash(config_b)

    rows = [("SYN001", date(2024, 1, 2), 100), ("SYN002", date(2024, 1, 2), 200)]
    data = versioning.data_hash(rows, calendar_version="v1")
    assert data == versioning.data_hash(list(reversed(rows)), calendar_version="v1")
    assert data != versioning.data_hash(rows, calendar_version="v2")

    identity = {"dataset": "synthetic", "config_hash": "c", "data_hash": data, "code_git_sha": "abc"}
    assert versioning.walkforward_run_id(**identity) == versioning.walkforward_run_id(**identity)
    assert versioning.walkforward_run_id(**identity) != versioning.walkforward_run_id(**identity | {"code_git_sha": "abd"})
