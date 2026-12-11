"""FSC collector and public-demo guards, offline: a mock transport stands in for the portal."""

from dataclasses import replace
from datetime import date, datetime

import httpx
import pytest
from typer.testing import CliRunner

from brier.api.main import create_app
from brier.calendar import load_calendar
from brier.cli import app
from brier.labels import RULE_ASSUMED
from brier.settings import load_settings
from brier.sources import fsc
from brier.timeutil import KST
from brier.validation.versioning import is_releasable

KEY = "secret+key/=="
TICKER = "005930"


def item(bas_dt, code=TICKER, close="71,000"):
    return {
        "basDt": bas_dt, "srtnCd": code, "itmsNm": "삼성전자", "mrktCtg": "KOSPI", "mkp": "70000",
        "hipr": "71500", "lopr": "69800", "clpr": close, "trqu": "1000", "lstgStCnt": "5969782550",
    }


def document(items, total, code="00"):
    body = {"totalCount": total, "items": {"item": items} if items else ""}
    return {"response": {"header": {"resultCode": code, "resultMsg": "NORMAL SERVICE."}, "body": body}}


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def no_sleep(_seconds):
    return None


def test_pages_until_total_count_with_exclusive_end():
    seen = []

    def handler(request):
        params = request.url.params
        seen.append(dict(params))
        pages = {"1": [item("20240102"), item("20240103")], "2": [item("20240104")]}
        return httpx.Response(200, json=document(pages[params["pageNo"]], 3))

    with client(handler) as http:
        pages = list(fsc.fetch_range(
            http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=fsc.end_exclusive(date(2024, 1, 4)),
            page_size=2, url="https://example.test/op", sleep=no_sleep,
        ))
    assert [len(page.items) for page in pages] == [2, 1]
    assert seen[0]["beginBasDt"] == "20240102" and seen[0]["endBasDt"] == "20240105"
    assert seen[0]["serviceKey"] == KEY and seen[0]["likeSrtnCd"] == TICKER and seen[0]["resultType"] == "json"


def test_retries_server_errors_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json=document([item("20240102")], 1))

    with client(handler) as http:
        page = fsc.fetch_page(http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=date(2024, 1, 3),
                              page=1, url="https://example.test/op", sleep=no_sleep)
    assert len(calls) == 3 and page.total_count == 1


def test_key_error_is_reported_without_the_key():
    xml = f"<OpenAPI_ServiceResponse><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR {KEY}</returnAuthMsg>"

    with client(lambda request: httpx.Response(200, text=xml)) as http, pytest.raises(fsc.FscError) as error:
        fsc.fetch_page(http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=date(2024, 1, 3),
                       page=1, url="https://example.test/op", sleep=no_sleep)
    assert "SERVICE_KEY_IS_NOT_REGISTERED_ERROR" in str(error.value) and KEY not in str(error.value)

    with client(lambda request: httpx.Response(500)) as http, pytest.raises(fsc.FscError, match="after 3 attempts"):
        fsc.fetch_page(http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=date(2024, 1, 3),
                       page=1, url="https://example.test/op", sleep=no_sleep)

    with client(lambda request: httpx.Response(200, json=document([], 0, code="22"))) as http, \
            pytest.raises(fsc.FscError, match="resultCode 22"):
        fsc.fetch_page(http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=date(2024, 1, 3),
                       page=1, url="https://example.test/op", sleep=no_sleep)


def test_parse_keeps_exact_code_and_marks_rule_assumed_availability():
    calendar = load_calendar()
    ingested = datetime(2026, 12, 11, 18, 0, tzinfo=KST)
    single = document(item("20240105"), 1)["response"]["body"]
    assert fsc._items(single) == [item("20240105")]  # one row arrives as an object, not a list
    bars = fsc.parse_items(
        [item("20240105"), item("20240104", code="0059300"), item("20240104")],
        ticker=TICKER, calendar=calendar, ingested_at=ingested,
    )
    assert [bar.trade_date for bar in bars] == [date(2024, 1, 4), date(2024, 1, 5)]
    friday = bars[1]
    assert friday.close == 71000 and friday.market == "KOSPI"
    assert friday.availability_basis == RULE_ASSUMED
    assert friday.available_at == datetime(2024, 1, 8, 13, 0, tzinfo=KST)  # next trading day 13:00
    assert friday.ingested_at == ingested
    with pytest.raises(fsc.FscError, match="lacks fields"):
        fsc.parse_items([{"basDt": "20240104", "srtnCd": TICKER}], ticker=TICKER, calendar=calendar, ingested_at=ingested)
    with pytest.raises(fsc.FscError, match="marks closed"):
        fsc.parse_items([item("20240106")], ticker=TICKER, calendar=calendar, ingested_at=ingested)


def test_public_demo_refuses_real_data(monkeypatch):
    with pytest.raises(RuntimeError, match="PUBLIC_DEMO=1 requires DATASET=synthetic"):
        create_app(replace(load_settings(), dataset="fsc", public_demo=True))
    create_app(replace(load_settings(), dataset="synthetic", public_demo=True))

    runner = CliRunner()
    monkeypatch.setenv("PUBLIC_DEMO", "1")
    monkeypatch.setenv("DATASET", "fsc")
    result = runner.invoke(app, ["fsc", "probe", "--ticker", TICKER, "--from", "2024-01-02", "--to", "2024-01-31"])
    assert result.exit_code != 0 and "PUBLIC_DEMO=1" in result.output
    monkeypatch.setenv("PUBLIC_DEMO", "0")
    monkeypatch.delenv(fsc.KEY_ENV, raising=False)
    result = runner.invoke(app, ["fsc", "probe", "--ticker", TICKER, "--from", "2024-01-02", "--to", "2024-01-31"])
    assert isinstance(result.exception, fsc.FscError) and fsc.KEY_ENV in str(result.exception)


def test_public_runs_need_a_clean_known_commit():
    assert is_releasable("0123456789abcdef0123456789abcdef01234567")
    assert not is_releasable("0123456789abcdef0123456789abcdef01234567-dirty-abcdef012345")
    assert not is_releasable("unknown")


def test_encoded_key_and_error_codes_are_redacted():
    from urllib.parse import quote

    echoed = f"https://apis.data.go.kr/op?serviceKey={quote(KEY, safe='')}&pageNo=1"
    with client(lambda request: httpx.Response(400, text=echoed)) as http, pytest.raises(fsc.FscError) as error:
        fsc.fetch_page(http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=date(2024, 1, 3),
                       page=1, url="https://example.test/op", sleep=no_sleep)
    assert quote(KEY, safe="") not in str(error.value) and KEY not in str(error.value)

    body = document([], 0, code="30")
    body["response"]["header"]["resultMsg"] = f"key {KEY} not registered"
    with client(lambda request: httpx.Response(200, json=body)) as http, pytest.raises(fsc.FscError) as error:
        fsc.fetch_page(http, key=KEY, ticker=TICKER, begin=date(2024, 1, 2), end_exclusive=date(2024, 1, 3),
                       page=1, url="https://example.test/op", sleep=no_sleep)
    assert KEY not in str(error.value)


def test_ticker_must_be_a_six_digit_code(tmp_path):
    for bad in ("../../x", "00593", "005930/..", "ABC123"):
        with pytest.raises(fsc.FscError, match="6-digit"):
            fsc.raw_path(tmp_path, bad, date(2024, 1, 2), date(2024, 1, 3), 1)
    assert fsc.raw_path(tmp_path, TICKER, date(2024, 1, 2), date(2024, 1, 3), 1).is_relative_to(tmp_path / "real" / "fsc")
