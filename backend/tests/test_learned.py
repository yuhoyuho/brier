"""Learned-model walk-forward: point-in-time features, monthly fits, tuning without leakage."""

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from brier.calendar import load_calendar
from brier.feature_set import FEATURE_NAMES, FeatureRow, TickerSeries, build_feature_rows, ticker_features
from brier.labels import default_prediction_at
from brier.models.learners import expand_grid, fit_model
from brier.timeutil import KST
from brier.validation.learned import WalkForwardSettings, tune, walk_forward


def kst(value):
    return datetime.fromisoformat(value).replace(tzinfo=KST)


@pytest.fixture(scope="module")
def calendar():
    return load_calendar()


def _bars(calendar, days, *, late=None):
    """Bars public at 13:00 on the next trading day and ingested 5 minutes later; `late` at 16:30."""
    bars = []
    for index, day in enumerate(days):
        public = datetime.combine(calendar.next_trading_day(day), datetime.min.time(), KST) + timedelta(hours=13)
        ingested = public + (timedelta(hours=3, minutes=30) if day == late else timedelta(minutes=5))
        close = 10000 + 37 * index + (index % 7) * 11
        bars.append({
            "trade_date": day, "open": close - 5, "high": close + 20, "low": close - 20, "close": close,
            "volume": 1000 + index, "available_at": public, "availability_basis": "observed", "ingested_at": ingested,
        })
    return bars


def test_features_use_only_bars_usable_at_the_cutoff(calendar):
    days = calendar.trading_days(date(2024, 1, 2), date(2024, 2, 29))
    late = date(2024, 2, 28)
    series = TickerSeries.from_bars(_bars(calendar, days, late=late))
    # On 2024-02-29 16:00 the 02-28 bar (public 02-29 13:00) has not been ingested yet (16:30).
    assert ticker_features(series, late, kst("2024-02-29T16:00")) is None
    assert ticker_features(series, late, kst("2024-02-29T16:40")) is not None
    # The window needs 21 usable bars ending at the base date.
    assert ticker_features(series, days[19], kst("2024-03-04T16:00")) is None
    stats = ticker_features(series, days[20], kst("2024-03-04T16:00"))
    assert stats["ret_20"] == pytest.approx(series.close[20] / series.close[0] - 1)


def test_feature_rows_skip_missing_windows_and_share_market_returns(calendar):
    days = calendar.trading_days(date(2024, 1, 2), date(2024, 2, 29))
    series = {"A": TickerSeries.from_bars(_bars(calendar, days)), "B": TickerSeries.from_bars(_bars(calendar, days[5:]))}
    base = days[22]
    day = calendar.next_trading_day(base)
    contexts = [
        {"ticker_code": code, "prediction_date": day, "prediction_at": default_prediction_at(day, calendar),
         "base_date": base, "target_date": calendar.next_trading_day(day)}
        for code in ("A", "B")
    ]
    rows, skips = build_feature_rows(series, contexts)
    assert [row.ticker_code for row in rows] == ["A"]
    assert skips == [("B", day, "missing_window")]
    assert len(rows[0].x) == len(FEATURE_NAMES)
    # With B's window too short, the market return is A's own return.
    assert rows[0].x[FEATURE_NAMES.index("mkt_ret_1")] == pytest.approx(rows[0].x[FEATURE_NAMES.index("ret_1")])


def _synthetic_rows(calendar, start, end, *, seed=7):
    """Feature rows with a learnable signal; each label is known shortly after its target bar."""
    rng = np.random.default_rng(seed)
    rows, labels = [], {}
    for day in calendar.trading_days(start, end):
        base = calendar.prev_trading_day(day)
        target = calendar.next_trading_day(day)
        known = default_prediction_at(calendar.next_trading_day(target), calendar) - timedelta(hours=2, minutes=58)
        for code in ("A", "B", "C"):
            x = tuple(float(v) for v in rng.normal(size=len(FEATURE_NAMES)))
            y = int(x[0] + 0.5 * rng.normal() > 0)
            rows.append(FeatureRow(code, day, base, target, x))
            labels[(code, base, target)] = {
                "y": y, "status": "confirmed", "availability_basis": "observed",
                "label_available_at": known, "target_ingested_at": known, "confirmed_at": known,
            }
    return rows, labels


def test_monthly_fits_use_only_labels_known_at_refit(calendar):
    rows, labels = _synthetic_rows(calendar, date(2023, 1, 2), date(2023, 8, 31))
    days = calendar.trading_days(date(2023, 7, 3), date(2023, 8, 31))
    settings = WalkForwardSettings(calibration_days=20, purge_days=2, min_train_rows=100)
    at = lambda day: default_prediction_at(day, calendar)  # noqa: E731
    result = walk_forward("logreg", {"C": 1.0, "calibration": "sigmoid"}, rows, labels, days, at, settings)

    assert [fit.fit_at for fit in result.fits] == [kst("2023-07-03T16:00"), kst("2023-08-01T16:00")]
    for fit in result.fits:
        refit_day = fit.fit_at.date()
        # A label resolves at 13:02 two trading days after its prediction date: D <= R - 2 trading days.
        assert fit.calib_to == calendar.prev_trading_day(calendar.prev_trading_day(refit_day))
        assert fit.train_to < fit.calib_from
        assert fit.model.calibrated and fit.n_calib == 3 * 20
    july = [p for p in result.predictions if p.prediction_date.month == 7]
    assert {p.fit_index for p in july} == {0}
    assert len(result.predictions) == 3 * len(days)
    assert all(0 < p.p_up < 1 for p in result.predictions)


def test_too_little_history_skips_the_month(calendar):
    rows, labels = _synthetic_rows(calendar, date(2023, 1, 2), date(2023, 2, 28))
    days = calendar.trading_days(date(2023, 2, 1), date(2023, 2, 28))
    at = lambda day: default_prediction_at(day, calendar)  # noqa: E731
    result = walk_forward("logreg", {"C": 1.0}, rows, labels, days, at, WalkForwardSettings(min_train_rows=500))
    assert result.fits == [] and result.predictions == []
    assert {reason for _, _, reason in result.skips} == {"insufficient_training"}


def test_tuning_ignores_labels_unknown_at_selection(calendar):
    rows, labels = _synthetic_rows(calendar, date(2023, 1, 2), date(2023, 8, 31))
    days = calendar.trading_days(date(2023, 6, 1), date(2023, 8, 31))
    at = lambda day: default_prediction_at(day, calendar)  # noqa: E731
    settings = WalkForwardSettings(calibration_days=20, purge_days=2, min_train_rows=100)
    selected_at = kst("2023-07-03T16:00")
    result = tune("logreg", {"C": [0.01, 1.0]}, {}, rows, labels, days, at, selected_at, settings)
    # Only predictions whose labels were known by 07-03 16:00 are scored (prediction date <= 06-29).
    known = [d for d in days if labels[("A", calendar.prev_trading_day(d), calendar.next_trading_day(d))]["confirmed_at"] <= selected_at]
    assert max(known) == date(2023, 6, 29)
    assert {score["n"] for score in result.scores} == {3 * len(known)}
    assert result.params == min(result.scores, key=lambda s: s["brier"])["params"]


def test_lightgbm_fit_is_deterministic():
    rng = np.random.default_rng(3)
    x = rng.normal(size=(400, len(FEATURE_NAMES)))
    y = (x[:, 0] + rng.normal(size=400) > 0).astype(int)
    (params,) = expand_grid(
        {"num_leaves": [7]},
        {"n_estimators": 50, "min_child_samples": 20, "learning_rate": 0.05, "subsample": 0.8,
         "colsample_bytree": 0.8, "seed": 42, "calibration": "sigmoid"},
    )
    first = fit_model("lgbm", params, x[:300], y[:300], x[300:], y[300:])
    second = fit_model("lgbm", params, x[:300], y[:300], x[300:], y[300:])
    assert first.artifact_sha256() == second.artifact_sha256()
    assert np.array_equal(first.predict(x[:20]), second.predict(x[:20]))
    assert first.calibrated


def test_label_for_a_different_target_does_not_train_the_row(calendar):
    rows, labels = _synthetic_rows(calendar, date(2023, 1, 2), date(2023, 8, 31))
    days = calendar.trading_days(date(2023, 7, 3), date(2023, 7, 31))
    at = lambda day: default_prediction_at(day, calendar)  # noqa: E731
    settings = WalkForwardSettings(calibration_days=20, purge_days=2, min_train_rows=100)
    # Same base dates, but every label now targets a later day than its feature row.
    shifted = {
        (code, base, calendar.next_trading_day(target)): label for (code, base, target), label in labels.items()
    }
    result = walk_forward("logreg", {"C": 1.0}, rows, shifted, days, at, settings)
    assert result.fits == []
    assert {reason for _, _, reason in result.skips} == {"insufficient_training"}
