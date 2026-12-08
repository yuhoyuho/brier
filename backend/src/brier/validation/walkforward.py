"""Training-row selection for walk-forward fits (docs/prediction-timeline.md, design decision D-a).

A label may be used at a cutoff only if it was actually known by then:

* every row: status `confirmed`, `y` present, and `label_available_at <= cutoff`;
* `observed` rows: the target bar's first ingest and the label record are also at or before
  the cutoff, so a target bar that arrived late stays out even after its public time passed;
* `rule_assumed` (backfilled) rows: the assumed public time alone decides, because the
  wall-clock time of a backfill says nothing about when the data was historically available.

The fit and the calibration split come from the same selection, so both obey one cutoff.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypeVar

from brier.labels import AVAILABILITY_BASES, OBSERVED
from brier.rows import field
from brier.timeutil import require_aware

Row = TypeVar("Row")

CONFIRMED = "confirmed"


def label_known_at(row: Any) -> datetime | None:
    """When the row's label became usable, or None if it is not usable at any cutoff."""
    if field(row, "status") != CONFIRMED or field(row, "y") is None:
        return None
    basis = field(row, "availability_basis")
    if basis not in AVAILABILITY_BASES:
        raise ValueError(f"unknown availability_basis: {basis!r}")
    instants = [field(row, "label_available_at")]
    if basis == OBSERVED:
        instants += [field(row, "target_ingested_at"), field(row, "confirmed_at")]
    if any(instant is None for instant in instants):
        return None
    return max(require_aware(instant, "label time") for instant in instants)


def is_label_known(row: Any, *, at: datetime) -> bool:
    known_at = label_known_at(row)
    return known_at is not None and known_at <= at


def select_training_rows(rows: Iterable[Row], *, fit_at: datetime) -> list[Row]:
    """Rows whose labels were known at `fit_at`, in input order."""
    require_aware(fit_at, "fit_at")
    return [row for row in rows if is_label_known(row, at=fit_at)]


@dataclass(frozen=True)
class FitCalibrationSplit:
    fit: list[Any]
    purged: list[Any]
    calibration: list[Any]


def split_fit_calibration(
    rows: Iterable[Row],
    *,
    fit_at: datetime,
    calibration_days: int,
    purge_days: int,
) -> FitCalibrationSplit:
    """Split rows known at `fit_at` into fit / purge gap / calibration by prediction date.

    Calibration takes the latest `calibration_days` distinct prediction dates among the
    selected rows. The `purge_days` dates just before it are dropped so that fit labels, which
    span two trading days, cannot overlap the calibration window.
    """
    if calibration_days < 0 or purge_days < 0:
        raise ValueError("calibration_days and purge_days must be non-negative")
    selected = select_training_rows(rows, fit_at=fit_at)
    dates: Sequence = sorted({field(row, "prediction_date") for row in selected})
    # Clamp at 0: a negative slice start would count from the end and silently shrink a window
    # when the history is shorter than requested (early walk-forward folds).
    calib_start = max(0, len(dates) - calibration_days)
    calib_dates = set(dates[calib_start:])
    remaining = dates[:calib_start]
    purge_dates = set(remaining[max(0, len(remaining) - purge_days) :])

    def ordered(predicate) -> list[Any]:
        chosen = [row for row in selected if predicate(field(row, "prediction_date"))]
        return sorted(chosen, key=lambda row: field(row, "prediction_date"))

    return FitCalibrationSplit(
        fit=ordered(lambda day: day not in calib_dates and day not in purge_dates),
        purged=ordered(lambda day: day in purge_dates),
        calibration=ordered(lambda day: day in calib_dates),
    )
