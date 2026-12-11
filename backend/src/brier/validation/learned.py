"""Monthly walk-forward for learned models (development plan 3.2).

On the first prediction day R of each month the model is refitted at R 16:00 KST. Training
rows are feature rows whose labels were known at that time (decision D-a); the latest
`calibration_days` prediction dates become the calibration window and the `purge_days` before
it are dropped (decision D-h). The month's predictions all use that single fit.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import numpy as np

from brier.feature_set import FeatureRow
from brier.models.learners import FittedModel, expand_grid, fit_model
from brier.validation.walkforward import is_label_known, split_fit_calibration

INSUFFICIENT_TRAINING = "insufficient_training"
# (ticker_code, base_date, target_date): a label only trains the row that predicts the same target.
LabelKey = tuple[str, date, date]


@dataclass(frozen=True)
class WalkForwardSettings:
    calibration_days: int = 60
    purge_days: int = 2
    min_train_rows: int = 200


@dataclass(frozen=True)
class Fit:
    fit_at: datetime
    train_from: date
    train_to: date
    calib_from: date | None
    calib_to: date | None
    n_train: int
    n_calib: int
    model: FittedModel


@dataclass(frozen=True)
class LearnedPrediction:
    ticker_code: str
    prediction_date: date
    base_date: date
    target_date: date
    p_up: float
    fit_index: int


@dataclass(frozen=True)
class WalkForwardResult:
    fits: list[Fit]
    predictions: list[LearnedPrediction]
    skips: list[tuple[str, date, str]]


class _Sample:
    """A feature row with its label, readable by brier.rows.field for the walk-forward helpers."""

    __slots__ = ("row", "label")

    def __init__(self, row: FeatureRow, label: Mapping[str, Any]) -> None:
        self.row = row
        self.label = label

    def __getattr__(self, name: str) -> Any:
        if name == "prediction_date":
            return self.row.prediction_date
        try:
            return self.label[name]
        except KeyError as error:
            raise AttributeError(name) from error


def _months(days: Sequence[date]) -> list[list[date]]:
    groups: dict[tuple[int, int], list[date]] = {}
    for day in sorted(days):
        groups.setdefault((day.year, day.month), []).append(day)
    return [groups[key] for key in sorted(groups)]


def walk_forward(
    model_key: str,
    params: dict[str, Any],
    feature_rows: Sequence[FeatureRow],
    labels: Mapping[LabelKey, Mapping[str, Any]],
    prediction_days: Sequence[date],
    prediction_at: Callable[[date], datetime],
    settings: WalkForwardSettings,
) -> WalkForwardResult:
    """Refit monthly and predict every feature row whose prediction date is in `prediction_days`."""
    by_date: dict[date, list[FeatureRow]] = {}
    for row in feature_rows:
        by_date.setdefault(row.prediction_date, []).append(row)
    labelled = [
        _Sample(row, labels[(row.ticker_code, row.base_date, row.target_date)])
        for row in feature_rows
        if (row.ticker_code, row.base_date, row.target_date) in labels
    ]
    width = len(feature_rows[0].x) if feature_rows else 0
    fits: list[Fit] = []
    predictions: list[LearnedPrediction] = []
    skips: list[tuple[str, date, str]] = []
    for month in _months(prediction_days):
        fit_at = prediction_at(month[0])
        split = split_fit_calibration(
            labelled, fit_at=fit_at, calibration_days=settings.calibration_days, purge_days=settings.purge_days
        )
        fitted = None
        if len(split.fit) >= settings.min_train_rows:
            fitted = fit_model(
                model_key,
                params,
                np.array([s.row.x for s in split.fit]),
                np.array([int(s.label["y"]) for s in split.fit]),
                np.array([s.row.x for s in split.calibration]).reshape(-1, width),
                np.array([int(s.label["y"]) for s in split.calibration]),
            )
        month_rows = [row for day in month for row in sorted(by_date.get(day, []), key=lambda r: r.ticker_code)]
        if fitted is None:
            skips.extend((row.ticker_code, row.prediction_date, INSUFFICIENT_TRAINING) for row in month_rows)
            continue
        fits.append(
            Fit(
                fit_at=fit_at,
                train_from=split.fit[0].row.prediction_date,
                train_to=split.fit[-1].row.prediction_date,
                calib_from=split.calibration[0].row.prediction_date if fitted.calibrated else None,
                calib_to=split.calibration[-1].row.prediction_date if fitted.calibrated else None,
                n_train=len(split.fit),
                n_calib=len(split.calibration) if fitted.calibrated else 0,
                model=fitted,
            )
        )
        if month_rows:
            probabilities = fitted.predict(np.array([row.x for row in month_rows]))
            predictions.extend(
                LearnedPrediction(
                    row.ticker_code, row.prediction_date, row.base_date, row.target_date, float(p), len(fits) - 1
                )
                for row, p in zip(month_rows, probabilities, strict=True)
            )
    return WalkForwardResult(fits, predictions, skips)


@dataclass(frozen=True)
class TuningResult:
    params: dict[str, Any]
    scores: list[dict[str, Any]]
    selected_at: datetime


def tune(
    model_key: str,
    grid: dict[str, list[Any]],
    fixed: dict[str, Any],
    feature_rows: Sequence[FeatureRow],
    labels: Mapping[LabelKey, Mapping[str, Any]],
    tuning_days: Sequence[date],
    prediction_at: Callable[[date], datetime],
    selected_at: datetime,
    settings: WalkForwardSettings,
) -> TuningResult:
    """Pick the setting with the lowest tuning-period Brier.

    Scores use only labels known at `selected_at` (the first evaluation prediction time), so no
    evaluation-period information enters the choice. Ties keep the earlier grid entry.
    """
    scores: list[dict[str, Any]] = []
    for params in expand_grid(grid, fixed):
        result = walk_forward(model_key, params, feature_rows, labels, tuning_days, prediction_at, settings)
        errors = [
            (prediction.p_up - int(label["y"])) ** 2
            for prediction in result.predictions
            if (label := labels.get((prediction.ticker_code, prediction.base_date, prediction.target_date))) is not None
            and is_label_known(label, at=selected_at)
        ]
        scores.append({"params": params, "n": len(errors), "brier": float(np.mean(errors)) if errors else None})
    scored = [entry for entry in scores if entry["brier"] is not None]
    if not scored:
        raise ValueError(f"{model_key}: no tuning predictions with known labels; widen the tuning period")
    best = min(scored, key=lambda entry: entry["brier"])
    return TuningResult(best["params"], scores, selected_at)
