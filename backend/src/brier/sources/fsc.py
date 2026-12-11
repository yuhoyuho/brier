"""FSC (금융위원회) 주식시세정보 collector for local backfills.

The public data portal documents the base address `GetStockSecuritiesInfoService_V2`, an
inclusive `beginBasDt` and an exclusive `endBasDt`; the operation path, field names and page
limits are still unverified (docs/development-plan.md §12, V-01..V-07), so the endpoint is
configurable and `brier fsc probe` records what an authenticated call actually returns.

Backfilled bars have no observed publication time: `available_at` is the rule-based next trading
day 13:00 KST and the basis is `rule_assumed`. `ingested_at` is the real first ingest time.
Raw pages are kept under `data/real/` (git-ignored); the key never leaves the process.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx

from brier.calendar import TradingCalendar
from brier.labels import RULE_ASSUMED, assumed_available_at
from brier.sources.synthetic import payload_hash
from brier.timeutil import KST

DEFAULT_ENDPOINT = "https://apis.data.go.kr/1160100/service/GetStockSecuritiesInfoService_V2/getStockPriceInfo"
KEY_ENV = "FSC_API_KEY"
ENDPOINT_ENV = "FSC_ENDPOINT"
SOURCE = "fsc"
PAGE_SIZE = 1000
RETRIES = 3
TICKER_PATTERN = re.compile(r"\d{6}")
# httpx logs every request URL (which carries serviceKey) at INFO; keep it quiet.
logging.getLogger("httpx").setLevel(logging.WARNING)
REQUIRED_FIELDS = ("basDt", "srtnCd", "itmsNm", "mkp", "hipr", "lopr", "clpr", "trqu", "lstgStCnt")


class FscError(RuntimeError):
    """A call that the portal answered with an error code, or that failed after retries."""


@dataclass(frozen=True)
class FscBar:
    ticker_code: str
    name: str
    market: str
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


@dataclass(frozen=True)
class Page:
    number: int
    total_count: int
    items: list[dict]
    raw: dict


def service_key() -> str:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise FscError(f"{KEY_ENV} is not set; put the decoded portal key in .env (never commit it)")
    return key


def endpoint() -> str:
    return os.environ.get(ENDPOINT_ENV, "").strip() or DEFAULT_ENDPOINT


def _redact(message: str, key: str) -> str:
    """Hide the key as sent (raw and percent-encoded, as it appears in echoed URLs)."""
    if not key:
        return message
    for form in {key, quote(key, safe=""), quote(key)}:
        message = message.replace(form, "***")
    return message


def check_ticker(ticker: str) -> str:
    if not TICKER_PATTERN.fullmatch(ticker):
        raise FscError(f"ticker must be a 6-digit short code, got {ticker!r}")
    return ticker


def _items(body: dict) -> list[dict]:
    # The portal returns `items: ""` for an empty page and a single object for one row.
    items = body.get("items") or {}
    item = items.get("item", []) if isinstance(items, dict) else []
    return [item] if isinstance(item, dict) else list(item)


def fetch_page(
    client: httpx.Client,
    *,
    key: str,
    ticker: str,
    begin: date,
    end_exclusive: date,
    page: int,
    page_size: int = PAGE_SIZE,
    url: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Page:
    check_ticker(ticker)
    params = {
        "serviceKey": key, "resultType": "json", "likeSrtnCd": ticker, "numOfRows": page_size, "pageNo": page,
        "beginBasDt": begin.strftime("%Y%m%d"), "endBasDt": end_exclusive.strftime("%Y%m%d"),
    }
    last_error = ""
    for attempt in range(RETRIES):
        try:
            response = client.get(url or endpoint(), params=params, timeout=30.0)
        except httpx.TransportError as error:
            last_error = f"{type(error).__name__}: {error}"
        else:
            if response.status_code < 500:
                break
            last_error = f"HTTP {response.status_code}"
        if attempt < RETRIES - 1:
            sleep(2.0**attempt)
    else:
        raise FscError(_redact(f"FSC request failed after {RETRIES} attempts: {last_error}", key))
    if response.status_code != 200:
        raise FscError(_redact(f"FSC HTTP {response.status_code}: {response.text[:200]}", key))
    try:
        document = response.json()
    except ValueError as error:
        # Key errors come back as XML (`SERVICE_KEY_IS_NOT_REGISTERED_ERROR`) even with resultType=json.
        raise FscError(_redact(f"FSC returned non-JSON: {response.text[:200]}", key)) from error
    header = document.get("response", {}).get("header", {})
    if header.get("resultCode") != "00":
        raise FscError(_redact(f"FSC resultCode {header.get('resultCode')}: {header.get('resultMsg')}", key))
    body = document["response"].get("body", {})
    return Page(page, int(body.get("totalCount", 0)), _items(body), document)


def fetch_range(
    client: httpx.Client, *, key: str, ticker: str, begin: date, end_exclusive: date, page_size: int = PAGE_SIZE,
    url: str | None = None, sleep: Callable[[float], None] = time.sleep,
) -> Iterator[Page]:
    """Every page for one ticker and date range, following `pageNo` until `totalCount` is covered."""
    number, seen = 1, 0
    while True:
        page = fetch_page(
            client, key=key, ticker=ticker, begin=begin, end_exclusive=end_exclusive, page=number,
            page_size=page_size, url=url, sleep=sleep,
        )
        yield page
        seen += len(page.items)
        if not page.items or seen >= page.total_count:
            return
        number += 1


def raw_path(data_dir: Path, ticker: str, begin: date, end_exclusive: date, page: int) -> Path:
    check_ticker(ticker)
    return data_dir / "real" / "fsc" / ticker / f"{begin:%Y%m%d}-{end_exclusive:%Y%m%d}-p{page}.json"


def save_raw(page: Page, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(page.raw, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def _int(value: object) -> int:
    return int(str(value).replace(",", ""))


def parse_items(
    items: list[dict], *, ticker: str, calendar: TradingCalendar, ingested_at: datetime
) -> list[FscBar]:
    """Exact-code rows as bars. `likeSrtnCd` is a prefix match, so other codes are dropped."""
    bars = []
    for item in items:
        missing = [field for field in REQUIRED_FIELDS if field not in item]
        if missing:
            raise FscError(f"FSC item for {item.get('srtnCd')} lacks fields {missing} (V-02)")
        if item["srtnCd"] != ticker:
            continue
        trade_date = datetime.strptime(item["basDt"], "%Y%m%d").date()
        if not calendar.is_trading_day(trade_date):
            raise FscError(f"FSC returned {ticker} on {trade_date}, which the KRX calendar marks closed (V-08)")
        bars.append(
            FscBar(
                ticker_code=ticker, name=item["itmsNm"], market=item.get("mrktCtg", "KRX"), trade_date=trade_date,
                open=_int(item["mkp"]), high=_int(item["hipr"]), low=_int(item["lopr"]), close=_int(item["clpr"]),
                volume=_int(item["trqu"]), listed_shares=_int(item["lstgStCnt"]),
                available_at=assumed_available_at(trade_date, calendar), availability_basis=RULE_ASSUMED,
                ingested_at=ingested_at, payload_hash=payload_hash(item),
            )
        )
    return sorted(bars, key=lambda bar: bar.trade_date)


def now_kst() -> datetime:
    return datetime.now(KST).replace(microsecond=0)


def end_exclusive(to: date) -> date:
    return to + timedelta(days=1)
