"""Logistic regression and LightGBM with shared preprocessing and optional Platt calibration.

Preprocessing (winsorise at the 1st/99th percentile, then standardise) is fitted on the fit
rows only. Platt calibration is fitted on the separate calibration rows (development plan 3.2).
Everything is single-threaded and seeded so a replay reproduces every probability.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression

LOGREG = "logreg"
LGBM = "lgbm"
LEARNED_MODELS = (LOGREG, LGBM)
CALIBRATION_METHODS = ("none", "sigmoid")
MIN_CALIBRATION_ROWS = 20  # development plan 3.5: calibration window n < 20 is too small
EPS = 1e-6


@dataclass(frozen=True)
class Preprocessor:
    lower: np.ndarray
    upper: np.ndarray
    mean: np.ndarray
    scale: np.ndarray

    @classmethod
    def fit(cls, x: np.ndarray) -> Preprocessor:
        lower = np.percentile(x, 1, axis=0)
        upper = np.percentile(x, 99, axis=0)
        clipped = np.clip(x, lower, upper)
        scale = clipped.std(axis=0)
        return cls(lower, upper, clipped.mean(axis=0), np.where(scale > 0, scale, 1.0))

    def transform(self, x: np.ndarray) -> np.ndarray:
        return (np.clip(x, self.lower, self.upper) - self.mean) / self.scale


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p)).reshape(-1, 1)


@dataclass
class FittedModel:
    model_key: str
    params: dict[str, Any]
    preprocessor: Preprocessor
    estimator: Any
    platt: LogisticRegression | None

    @property
    def calibrated(self) -> bool:
        return self.platt is not None

    def predict(self, x: np.ndarray) -> np.ndarray:
        raw = self.estimator.predict_proba(self.preprocessor.transform(x))[:, 1]
        if self.platt is None:
            return raw
        return self.platt.predict_proba(_logit(raw))[:, 1]

    def artifact_sha256(self) -> str:
        """Fingerprint of the fitted state (coefficients or booster dump plus preprocessing)."""
        digest = hashlib.sha256()
        for array in (self.preprocessor.lower, self.preprocessor.upper, self.preprocessor.mean, self.preprocessor.scale):
            digest.update(np.ascontiguousarray(array, dtype=np.float64).tobytes())
        if self.model_key == LOGREG:
            digest.update(self.estimator.coef_.tobytes() + self.estimator.intercept_.tobytes())
        else:
            digest.update(self.estimator.booster_.model_to_string().encode())
        if self.platt is not None:
            digest.update(self.platt.coef_.tobytes() + self.platt.intercept_.tobytes())
        return "sha256:" + digest.hexdigest()


def _estimator(model_key: str, params: dict[str, Any]):
    if model_key == LOGREG:
        # scikit-learn 1.10 renamed the inverse strength C to alpha = 1/C (same objective).
        return LogisticRegression(alpha=1.0 / float(params["C"]), max_iter=1000)
    if model_key == LGBM:
        import lightgbm

        return lightgbm.LGBMClassifier(
            num_leaves=int(params["num_leaves"]),
            n_estimators=int(params["n_estimators"]),
            min_child_samples=int(params["min_child_samples"]),
            learning_rate=float(params["learning_rate"]),
            subsample=float(params["subsample"]),
            subsample_freq=1,
            colsample_bytree=float(params["colsample_bytree"]),
            random_state=int(params["seed"]),
            n_jobs=1,
            deterministic=True,
            force_row_wise=True,
            verbose=-1,
        )
    raise ValueError(f"unknown model {model_key!r}")


def fit_model(
    model_key: str,
    params: dict[str, Any],
    x_fit: np.ndarray,
    y_fit: np.ndarray,
    x_calib: np.ndarray,
    y_calib: np.ndarray,
) -> FittedModel | None:
    """Fit one model; None when the fit rows hold a single class. Calibration is skipped (and
    recorded as such) when it is not requested or its window is too small or single-class."""
    if len(np.unique(y_fit)) < 2:
        return None
    preprocessor = Preprocessor.fit(x_fit)
    estimator = _estimator(model_key, params).fit(preprocessor.transform(x_fit), y_fit)
    fitted = FittedModel(model_key, params, preprocessor, estimator, None)
    if params.get("calibration") == "sigmoid" and len(y_calib) >= MIN_CALIBRATION_ROWS and len(np.unique(y_calib)) == 2:
        raw = estimator.predict_proba(preprocessor.transform(x_calib))[:, 1]
        fitted.platt = LogisticRegression(alpha=1e-6, max_iter=1000).fit(_logit(raw), y_calib)
    return fitted


def expand_grid(grid: dict[str, list[Any]], fixed: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Every combination of `grid`, in a stable order, merged over `fixed`."""
    combos: list[dict[str, Any]] = [dict(fixed or {})]
    for name in sorted(grid):
        combos = [combo | {name: value} for combo in combos for value in grid[name]]
    for combo in combos:
        if combo.get("calibration", "none") not in CALIBRATION_METHODS:
            raise ValueError(f"calibration must be one of {CALIBRATION_METHODS}")
    return combos


def params_key(params: dict[str, Any]) -> str:
    return json.dumps(params, sort_keys=True, separators=(",", ":"))
