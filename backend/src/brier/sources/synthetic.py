"""Deterministic synthetic daily bars in the FSC response shape.

The generator also decides each bar's simulated first-ingest time (design decision D-d), so a
batch replayed into the same database reproduces every point-in-time decision exactly. A small
share of bars arrives after the 16:00 prediction cutoff to exercise the late-arrival path.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from brier.calendar import TradingCalendar
from brier.labels import OBSERVED, assumed_available_at

GENERATOR_VERSION = 1
MARKET = "SYNTH"
LATE_ARRIVAL_RATE = 0.02
LATE_ARRIVAL_DELAY = timedelta(hours=3, minutes=10)  # 13:00 + 3h10m lands after 16:00
NAMES = (
    "합성전자", "합성바이오", "합성화학", "합성금융", "합성통신",
    "합성에너지", "합성자동차", "합성유통", "합성건설", "합성게임",
)


@dataclass(frozen=True)
class SyntheticBar:
    ticker_code: str
    name: str
    trade_date: date
    open: int
    high: int
    low: int
    close: int
    volume: int
    listed_shares: int
    available_at: datetime
    availability_basis: str
    ingested_at: datetime
    payload_hash: str


def ticker_codes(count: int) -> list[tuple[str, str]]:
    if not 1 <= count <= len(NAMES):
        raise ValueError(f"tickers must be between 1 and {len(NAMES)}")
    return [(f"SYN{index + 1:03d}", NAMES[index]) for index in range(count)]


def _tick(value: float) -> int:
    return max(10, int(round(value / 10.0)) * 10)


def generate(seed: int, tickers: int, start: date, end: date, calendar: TradingCalendar) -> dict:
    """An FSC-shaped document (`response.body.items.item`) plus generator metadata."""
    rng = random.Random(seed)
    days = calendar.trading_days(start, end)
    items: list[dict] = []
    for code, name in ticker_codes(tickers):
        price = rng.randint(200, 800) * 100.0
        shares = rng.randint(10, 200) * 1_000_000
        for day in days:
            previous = price
            close = _tick(previous * math.exp(rng.gauss(0.0002, 0.018)))
            open_ = _tick(previous * math.exp(rng.gauss(0.0, 0.006)))
            high = max(open_, close, _tick(max(open_, close) * (1 + abs(rng.gauss(0.0, 0.006)))))
            low = min(open_, close, _tick(min(open_, close) * (1 - abs(rng.gauss(0.0, 0.006)))))
            volume = int(rng.lognormvariate(12.0, 0.5))
            available_at = assumed_available_at(day, calendar)
            late = rng.random() < LATE_ARRIVAL_RATE
            delay = LATE_ARRIVAL_DELAY if late else timedelta(minutes=rng.randint(1, 20))
            items.append(
                {
                    "basDt": day.strftime("%Y%m%d"),
                    "srtnCd": code,
                    "itmsNm": name,
                    "mrktCtg": MARKET,
                    "mkp": str(open_),
                    "hipr": str(high),
                    "lopr": str(low),
                    "clpr": str(close),
                    "trqu": str(volume),
                    "lstgStCnt": str(shares),
                    "_simulated": {"ingested_at": (available_at + delay).isoformat()},
                }
            )
            price = float(close)
    return {
        "generator": {
            "name": "brier-synthetic",
            "version": GENERATOR_VERSION,
            "seed": seed,
            "tickers": tickers,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "calendar_version": calendar.version,
        },
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL SERVICE."},
            "body": {
                "numOfRows": len(items),
                "pageNo": 1,
                "totalCount": len(items),
                "items": {"item": items},
            },
        },
    }


def data_file(data_dir: Path) -> Path:
    return data_dir / "synthetic" / "prices.json"


def write_document(document: dict, path: Path) -> str:
    """Write canonical JSON and return its SHA-256 so identical seeds give identical files."""
    payload = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def payload_hash(item: dict) -> str:
    source = {key: value for key, value in item.items() if not key.startswith("_")}
    canonical = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def parse_bars(document: dict, calendar: TradingCalendar) -> list[SyntheticBar]:
    bars = []
    for item in document["response"]["body"]["items"]["item"]:
        trade_date = datetime.strptime(item["basDt"], "%Y%m%d").date()
        bars.append(
            SyntheticBar(
                ticker_code=item["srtnCd"],
                name=item["itmsNm"],
                trade_date=trade_date,
                open=int(item["mkp"]),
                high=int(item["hipr"]),
                low=int(item["lopr"]),
                close=int(item["clpr"]),
                volume=int(item["trqu"]),
                listed_shares=int(item["lstgStCnt"]),
                available_at=assumed_available_at(trade_date, calendar),
                availability_basis=OBSERVED,
                ingested_at=datetime.fromisoformat(item["_simulated"]["ingested_at"]),
                payload_hash=payload_hash(item),
            )
        )
    return sorted(bars, key=lambda bar: (bar.ticker_code, bar.trade_date))
