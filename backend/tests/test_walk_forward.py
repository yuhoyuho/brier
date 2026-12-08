from datetime import date, datetime

import pytest


def kst(value):
    return datetime.fromisoformat(f"{value}+09:00")


@pytest.mark.parametrize(
    ("cutoff", "expected"),
    [
        ("2026-12-08T13:05:00", {"ready", "backfilled"}),
        ("2026-12-08T13:10:00", {"ready", "backfilled"}),
        ("2026-12-08T13:12:00", {"ready", "backfilled", "late"}),
    ],
)
def test_fit_uses_labels_known_by_cutoff(cutoff, expected):
    from brier.validation.walkforward import select_training_rows

    late = {
        "key": "late",
        "target_date": date(2026, 12, 7),
        "label_available_at": kst("2026-12-08T13:00:00"),
        "target_ingested_at": kst("2026-12-08T13:10:00"),
        "confirmed_at": kst("2026-12-08T13:12:00"),
        "availability_basis": "observed",
        "status": "confirmed",
        "y": 1,
    }
    ready = {
        **late,
        "key": "ready",
        "target_ingested_at": kst("2026-12-08T13:01:00"),
        "confirmed_at": kst("2026-12-08T13:03:00"),
        "y": 0,
    }
    backfilled = {**late, "key": "backfilled", "availability_basis": "rule_assumed"}
    pending = {**late, "key": "pending", "confirmed_at": None, "status": "pending", "y": None}
    void = {**ready, "key": "void", "status": "void_corporate_action", "y": None}

    actual = select_training_rows(
        [late, pending, ready, backfilled, void],
        fit_at=kst(cutoff),
    )
    assert {row["key"] for row in actual} == expected


def _labelled(prediction_date, target_date, *, confirmed_at):
    return {
        "key": prediction_date.isoformat(),
        "prediction_date": prediction_date,
        "target_date": target_date,
        "label_available_at": kst(f"{target_date}T13:00:00"),
        "target_ingested_at": kst(f"{target_date}T13:00:00"),
        "confirmed_at": confirmed_at,
        "availability_basis": "observed",
        "status": "confirmed",
        "y": 1,
    }


def test_fit_and_calibration_share_the_cutoff():
    from brier.validation.walkforward import split_fit_calibration

    # Prediction dates 11-30 .. 12-04 with targets on the next trading day.
    dates = [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)]
    targets = dates[1:] + [date(2026, 12, 7)]
    rows = [
        _labelled(day, target, confirmed_at=kst(f"{target}T13:02:00"))
        for day, target in zip(dates, targets)
    ]
    # The Friday prediction's Monday target is published 12-08 13:00 but recorded at 13:12.
    rows[-1]["label_available_at"] = kst("2026-12-08T13:00:00")
    rows[-1]["target_ingested_at"] = kst("2026-12-08T13:10:00")
    rows[-1]["confirmed_at"] = kst("2026-12-08T13:12:00")

    before = split_fit_calibration(rows, fit_at=kst("2026-12-08T13:05:00"), calibration_days=2, purge_days=1)
    assert [row["key"] for row in before.calibration] == ["2026-12-02", "2026-12-03"]
    assert [row["key"] for row in before.purged] == ["2026-12-01"]
    assert [row["key"] for row in before.fit] == ["2026-11-30"]

    after = split_fit_calibration(rows, fit_at=kst("2026-12-08T13:12:00"), calibration_days=2, purge_days=1)
    assert [row["key"] for row in after.calibration] == ["2026-12-03", "2026-12-04"]
    assert [row["key"] for row in after.purged] == ["2026-12-02"]
    assert [row["key"] for row in after.fit] == ["2026-11-30", "2026-12-01"]


@pytest.mark.parametrize(
    ("calibration_days", "purge_days", "fit", "purged", "calibration"),
    [
        (5, 0, [], [], ["2026-11-30", "2026-12-01", "2026-12-02"]),
        (1, 5, [], ["2026-11-30", "2026-12-01"], ["2026-12-02"]),
        (0, 0, ["2026-11-30", "2026-12-01", "2026-12-02"], [], []),
    ],
)
def test_short_history_does_not_shrink_windows(calibration_days, purge_days, fit, purged, calibration):
    from brier.validation.walkforward import split_fit_calibration

    dates = [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)]
    rows = [
        _labelled(day, target, confirmed_at=kst(f"{target}T13:02:00"))
        for day, target in zip(dates, dates[1:] + [date(2026, 12, 3)])
    ]
    split = split_fit_calibration(
        rows, fit_at=kst("2026-12-08T16:00:00"), calibration_days=calibration_days, purge_days=purge_days
    )
    assert [row["key"] for row in split.fit] == fit
    assert [row["key"] for row in split.purged] == purged
    assert [row["key"] for row in split.calibration] == calibration


def test_naive_fit_cutoff_is_rejected():
    from brier.validation.walkforward import select_training_rows

    with pytest.raises(ValueError, match="UTC offset"):
        select_training_rows([], fit_at=datetime(2026, 12, 8, 13, 12))
