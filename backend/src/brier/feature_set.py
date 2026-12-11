"""Feature set `fs_v1` (development plan 3.4), computed only from bars usable at each cutoff.

For a prediction on trading day D the cutoff is D 16:00 KST. Every window ends at the base bar
and contains only bars whose public (and, for observed bars, first-ingest) time has passed by
the cutoff, so a bar that arrives late never enters an earlier feature row.
"""

from __future__ import annotations

import hashlib
import math
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from statistics import fmean, pstdev
from typing import Any

from brier.labels import OBSERVED
from brier.rows import field

FEATURE_SET = "fs_v1"
WINDOW = 20
TICKER_FEATURES = ("ret_1", "ret_5", "ret_20", "vol_20", "range_1", "gap_1", "ma_dist_20", "vol_ratio_20")
FEATURE_NAMES = (*TICKER_FEATURES, "mkt_ret_1", "mkt_ret_5", "dow_mon", "dow_tue", "dow_wed", "dow_thu", "dow_fri", "gap_days")
MISSING_WINDOW = "missing_window"


def feature_set_version() -> str:
    """`fs_v1+<module hash>`: changing the feature code changes the version recorded on runs."""
    digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:8]
    return f"{FEATURE_SET}+{digest}"


def usable_from(bar: Any) -> datetime:
    """The earliest cutoff at which a bar may be used (same rule as brier.features.is_usable)."""
    available_at = field(bar, "available_at")
    if field(bar, "availability_basis") == OBSERVED:
        return max(available_at, field(bar, "ingested_at"))
    return available_at


@dataclass(frozen=True)
class TickerSeries:
    dates: list[date]
    usable_from: list[datetime]
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]
    volume: list[float]

    @classmethod
    def from_bars(cls, bars: Iterable[Any]) -> TickerSeries:
        ordered = sorted(bars, key=lambda bar: field(bar, "trade_date"))
        return cls(
            dates=[field(b, "trade_date") for b in ordered],
            usable_from=[usable_from(b) for b in ordered],
            open=[float(field(b, "open")) for b in ordered],
            high=[float(field(b, "high")) for b in ordered],
            low=[float(field(b, "low")) for b in ordered],
            close=[float(field(b, "close")) for b in ordered],
            volume=[float(field(b, "volume")) for b in ordered],
        )

    def window(self, base_date: date, cutoff: datetime, size: int) -> list[int] | None:
        """Indexes of the last `size` bars usable at `cutoff`, ending exactly at `base_date`."""
        end = bisect_right(self.dates, base_date)
        if end == 0 or self.dates[end - 1] != base_date or self.usable_from[end - 1] > cutoff:
            return None
        chosen: list[int] = []
        for index in range(end - 1, -1, -1):
            if self.usable_from[index] <= cutoff:
                chosen.append(index)
                if len(chosen) == size:
                    return chosen[::-1]
        return None


def ticker_features(series: TickerSeries, base_date: date, cutoff: datetime) -> dict[str, float] | None:
    """Per-ticker features from the 21 usable bars ending at the base bar, or None if too short."""
    idx = series.window(base_date, cutoff, WINDOW + 1)
    if idx is None:
        return None
    close = [series.close[i] for i in idx]
    volume = [series.volume[i] for i in idx]
    t = idx[-1]
    returns = [close[k] / close[k - 1] - 1 for k in range(1, len(close))]
    mean_volume = fmean(volume[1:])
    return {
        "ret_1": close[-1] / close[-2] - 1,
        "ret_5": close[-1] / close[-6] - 1,
        "ret_20": close[-1] / close[0] - 1,
        "vol_20": pstdev(returns),
        "range_1": (series.high[t] - series.low[t]) / close[-1],
        "gap_1": series.open[t] / close[-2] - 1,
        "ma_dist_20": close[-1] / fmean(close[1:]) - 1,
        "vol_ratio_20": volume[-1] / mean_volume if mean_volume > 0 else 1.0,
    }


@dataclass(frozen=True)
class FeatureRow:
    ticker_code: str
    prediction_date: date
    base_date: date
    target_date: date
    x: tuple[float, ...]


def build_feature_rows(
    series: Mapping[str, TickerSeries],
    contexts: Iterable[Any],
) -> tuple[list[FeatureRow], list[tuple[str, date, str]]]:
    """Feature rows for prediction contexts (ticker_code, prediction_date, prediction_at,
    base_date, target_date). Market returns average every ticker whose window ends at the
    same base date at the same cutoff. Returns (rows, skips)."""
    by_cutoff: dict[tuple[datetime, date], list[Any]] = {}
    for context in contexts:
        key = (field(context, "prediction_at"), field(context, "base_date"))
        by_cutoff.setdefault(key, []).append(context)

    rows: list[FeatureRow] = []
    skips: list[tuple[str, date, str]] = []
    for (cutoff, base_date), group in sorted(by_cutoff.items(), key=lambda item: item[0]):
        per_ticker = {
            code: ticker_features(series[code], base_date, cutoff)
            for code in sorted(series)
        }
        market = [stats for stats in per_ticker.values() if stats is not None]
        for context in sorted(group, key=lambda c: field(c, "ticker_code")):
            code = field(context, "ticker_code")
            stats = per_ticker.get(code)
            if stats is None:
                skips.append((code, field(context, "prediction_date"), MISSING_WINDOW))
                continue
            target_date = field(context, "target_date")
            dow = [1.0 if target_date.weekday() == day else 0.0 for day in range(5)]
            x = (
                *(stats[name] for name in TICKER_FEATURES),
                fmean(s["ret_1"] for s in market),
                fmean(s["ret_5"] for s in market),
                *dow,
                float((target_date - base_date).days),
            )
            if not all(math.isfinite(value) for value in x):
                skips.append((code, field(context, "prediction_date"), MISSING_WINDOW))
                continue
            rows.append(FeatureRow(code, field(context, "prediction_date"), base_date, target_date, x))
    return rows, skips
