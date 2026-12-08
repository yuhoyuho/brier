"""Baseline `baseline-rolling60`: the Laplace-smoothed up rate of a ticker's recent known labels.

On prediction date D the history is the same ticker's labels known at D's cutoff (the
walk-forward rule from brier.validation.walkforward), so a label recorded after the cutoff
never feeds the forecast. No refit is involved; it is recomputed for every prediction.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from brier.rows import field
from brier.validation.walkforward import select_training_rows

MODEL_KEY = "baseline"
INSUFFICIENT_HISTORY = "insufficient_history"


@dataclass(frozen=True)
class BaselineSpec:
    window: int = 60
    min_history: int = 20

    @property
    def model_version(self) -> str:
        return f"baseline-rolling{self.window}"


@dataclass(frozen=True)
class BaselineForecast:
    p_up: float | None
    n_history: int


def baseline_forecast(label_rows: Iterable[Any], *, at: datetime, spec: BaselineSpec) -> BaselineForecast:
    known = select_training_rows(label_rows, fit_at=at)
    recent = sorted(known, key=lambda row: field(row, "target_date"))[-spec.window :]
    n = len(recent)
    if n < spec.min_history:
        return BaselineForecast(p_up=None, n_history=n)
    ups = sum(int(field(row, "y")) for row in recent)
    return BaselineForecast(p_up=(ups + 1) / (n + 2), n_history=n)
