"""/assets/search: KAP directory + TEFAS seed + US universe, Turkish-insensitive ranking."""

from typing import Any

import httpx
import respx
from fastapi.testclient import TestClient

from app.domain.us_names import US_NAMES
from app.main import create_app
from app.news.tagger import US_ALIASES
from app.providers.registry import ProviderRegistry
from app.providers.tefas_provider import PRICE_URL
from app.search import tefas_seed
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import NOW, load_json


def _search(c: TestClient, q: str, **params: Any) -> list[dict[str, Any]]:
    r = c.get("/api/v1/assets/search", params={"q": q, **params})
    assert r.status_code == 200, r.text
    items: list[dict[str, Any]] = r.json()["items"]
    return items


def _client(fake_provider: FakePriceProvider | None = None) -> TestClient:
    registry = ProviderRegistry([fake_provider]) if fake_provider else None
    return TestClient(create_app(test_settings(), registry=registry, llm=None, clock=lambda: NOW))


def test_search_is_turkish_insensitive_and_ranked(mocked: respx.MockRouter) -> None:
    with _client() as c:
        thy = _search(c, "thyao")
        hava = _search(c, "turk hava")
        brand = _search(c, "THY")
        sise = _search(c, "şişe")
        fund = _search(c, "aft")
        apple = _search(c, "apple")
        global_only = _search(c, "a", market="GLOBAL", limit=50)
    assert thy[0] == {
        "symbol": "BIST:THYAO",
        "market": "BIST",
        "code": "THYAO",
        "name": "TÜRK HAVA YOLLARI A.O.",
        "asset_type": "stock",
        "match": "code",
    }
    assert hava[0]["symbol"] == "BIST:THYAO"
    assert brand[0]["symbol"] == "BIST:THYAO"  # brand alias "thy"
    assert sise[0]["symbol"] == "BIST:SISE"
    assert fund[0]["symbol"] == "TEFAS:AFT"
    assert fund[0]["asset_type"] == "fund"
    assert apple[0]["symbol"] == "NASDAQ:AAPL"
    assert {i["market"] for i in global_only} <= {"NASDAQ", "NYSE"}


def test_search_secondary_codes_and_limits(mocked: respx.MockRouter) -> None:
    with _client() as c:
        akmen = _search(c, "ak yatırım")
        empty = c.get("/api/v1/assets/search", params={"q": ""})
        too_many = c.get("/api/v1/assets/search", params={"q": "a", "limit": 51})
        bad_market = c.get("/api/v1/assets/search", params={"q": "a", "market": "MARS"})
        limited = _search(c, "a", limit=3)
    assert akmen[0]["symbol"] == "BIST:AKMEN"
    assert all(i["code"] != "AKM" for i in akmen)
    assert empty.status_code == too_many.status_code == bad_market.status_code == 422
    assert len(limited) == 3


def test_unknown_fund_code_is_verified_live(mocked: respx.MockRouter) -> None:
    route = mocked.post(PRICE_URL).mock(
        return_value=httpx.Response(200, json=load_json("tefas_aft_1m.json"))
    )
    with _client() as c:
        hit = _search(c, "ZZZ", market="TEFAS")
        again = _search(c, "zzz", market="TEFAS")
    assert hit[0]["symbol"] == "TEFAS:ZZZ"
    assert hit[0]["name"]  # name from the TEFAS payload
    assert again[0]["symbol"] == "TEFAS:ZZZ"
    assert route.call_count == 1  # remembered after the first lookup

    mocked.post(PRICE_URL).mock(
        return_value=httpx.Response(200, json={"errorCode": None, "resultList": []})
    )
    with _client() as c:
        assert _search(c, "QQQ", market="TEFAS") == []


def test_search_survives_kap_outage(fake_provider: FakePriceProvider) -> None:
    with respx.mock(assert_all_called=False) as router:
        router.route(host="www.kap.org.tr").mock(return_value=httpx.Response(503))
        with _client(fake_provider) as c:
            items = _search(c, "apple")
            bist = _search(c, "thyao", market="BIST")
    assert items[0]["symbol"] == "NASDAQ:AAPL"
    assert bist == []


def test_catalogs_are_consistent() -> None:
    assert set(US_NAMES) == set(US_ALIASES)
    codes = [code for code, _ in tefas_seed()]
    assert len(codes) == len(set(codes)) >= 50
    assert all(len(code) == 3 and name for code, name in tefas_seed())
