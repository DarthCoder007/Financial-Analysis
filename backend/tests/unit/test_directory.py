"""Building blocks of the market directory: direction, sentences, parsers, lists."""

import asyncio
import json
import re
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from typing import Any

import pytest

from app.core.language import Lang, use_lang
from app.directory import text
from app.directory.board import Snapshot, SnapshotBoard, snapshot
from app.directory.leveraged import BIST_LEVERAGE_INFO, LEVERAGED, RISK_WARNING
from app.directory.universe import bist_stocks, leveraged_etfs, us_stocks
from app.domain.symbols import Symbol, parse_symbol
from app.domain.trend import MIN_CLOSES, from_closes, from_fund_returns, since_break
from app.domain.us_names import US_NAMES
from app.llm.guards import forbidden_phrases
from app.news.directory import BistDirectory
from app.providers.bulk import BulkSeries
from app.providers.tcmb import parse_rates
from app.providers.tefas_provider import MIN_FUNDS, parse_fund_list, parse_fund_page
from app.providers.yahoo_spark import parse_spark
from app.schemas.common import Trend
from app.services.rates_service import GRAMS_PER_OUNCE, NOTE, gram_series
from tests.integration.conftest import fund_page, load_json

NOW = datetime(2026, 11, 20, 14, 0, tzinfo=UTC)
THYAO = parse_symbol("BIST:THYAO")
AAPL = parse_symbol("NASDAQ:AAPL")


def rising(n: int = 90, step: float = 1.004) -> list[float]:
    return [100 * step**i for i in range(n)]


def series(closes: list[float], at: datetime = NOW) -> BulkSeries:
    days = [at.date() - timedelta(days=len(closes) - 1 - i) for i in range(len(closes))]
    return BulkSeries(tuple(zip(days, closes, strict=True)), at, "TRY", 1000, "yfinance")


class TestTrend:
    def test_direction_of_closes(self) -> None:
        up, down = from_closes(rising()), from_closes(rising(step=0.996))
        assert up
        assert down
        assert (up.trend, down.trend) == (Trend.BULLISH, Trend.BEARISH)
        assert up.month_return == pytest.approx(1.004**21 - 1)
        assert down.month_return == pytest.approx(0.996**21 - 1)
        assert up.rsi == 100
        assert down.rsi == 0

    def test_flat_prices_have_no_direction(self) -> None:
        facts = from_closes([100.0] * 90)
        assert facts
        assert (facts.trend, facts.month_return) == (Trend.SIDEWAYS, 0)

    def test_price_back_under_its_average_is_not_bullish(self) -> None:
        closes = rising()
        facts = from_closes([*closes, closes[-1] * 0.9])
        assert facts
        assert facts.trend is Trend.SIDEWAYS

    def test_short_history_has_no_direction(self) -> None:
        assert from_closes(rising(MIN_CLOSES - 1)) is None
        assert from_closes(rising(MIN_CLOSES)) is not None
        assert from_closes([]) is None

    @pytest.mark.parametrize(
        ("month", "quarter", "expected"),
        [
            (0.01, 0.001, Trend.BULLISH),
            (0.0099, 0.2, Trend.SIDEWAYS),
            (0.05, 0.0, Trend.SIDEWAYS),
            (-0.01, -0.001, Trend.BEARISH),
            (-0.05, 0.02, Trend.SIDEWAYS),
            (None, 0.02, None),
            (0.02, None, None),
        ],
    )
    def test_direction_of_a_fund(
        self, month: float | None, quarter: float | None, expected: Trend | None
    ) -> None:
        assert from_fund_returns(month, quarter) is expected

    def test_history_starts_after_an_unadjusted_split(self) -> None:
        assert since_break([100.0, 101.0, 13.5, 13.6], 0.75, 1.3) == [13.5, 13.6]
        assert since_break([100.0, 10.0, 100.0], 0.75, 1.3) == [100.0]
        assert since_break([100.0, 91.0, 99.0], 0.75, 1.3) == [100.0, 91.0, 99.0]
        assert since_break([], 0.75, 1.3) == []


class TestSnapshot:
    def test_row_of_a_rising_stock(self) -> None:
        row = snapshot(THYAO, series(rising()), NOW)
        assert row.trend is Trend.BULLISH
        assert row.change_1d == pytest.approx(0.004)
        assert row.summary.tr.startswith("Yükseliş ağır basıyor")
        assert row.summary.en.startswith("Gains dominate")

    def test_a_split_is_not_a_daily_loss(self) -> None:
        """DUNYH on 2026-11-25: 109,10 -> 13,50 in the raw feed."""
        row = snapshot(THYAO, series([*rising(80), 13.5]), NOW)
        assert (row.price, row.change_1d, row.trend) == (13.5, None, None)
        assert row.summary == text.BROKEN

    def test_leveraged_moves_are_not_taken_for_splits(self) -> None:
        closes = rising(80)
        row = snapshot(AAPL, series([*closes, closes[-1] * 0.58]), NOW)
        assert row.change_1d == pytest.approx(-0.42)
        assert row.trend is not None

    def test_an_old_price_has_no_direction(self) -> None:
        row = snapshot(THYAO, series(rising(), NOW - timedelta(days=13)), NOW)
        assert (row.change_1d, row.trend, row.summary) == (None, None, text.STALE)


class TestSentences:
    def all_texts(self) -> list[str]:
        """Every sentence in both languages."""
        return [t for lang in Lang for t in self.texts_in(lang)]

    def texts_in(self, lang: Lang) -> list[str]:
        with use_lang(lang):
            return self._texts()

    def _texts(self) -> list[str]:
        fixed = [text.NO_DATA, text.PENDING, text.UNAVAILABLE, text.STALE, text.BROKEN]
        out = [t.get() for t in (*fixed, RISK_WARNING, BIST_LEVERAGE_INFO, NOTE)]
        out += [e.description for e in LEVERAGED.values()]
        for step in (1.004, 1.0, 0.996):
            facts = from_closes(rising(step=step))
            assert facts
            out.append(text.for_prices(facts))
        values = (None, -0.2, 0.0, 0.2)
        out += [
            text.for_fund(from_fund_returns(m, q), m, q, y)
            for m in values
            for q in values
            for y in values
        ]
        return out

    def test_no_advice_and_no_promise(self) -> None:
        for sentence in self.all_texts():
            assert not forbidden_phrases(sentence), sentence
            assert "yükselecek" not in sentence
            assert "düşecek" not in sentence
            assert " will " not in sentence

    def test_english_has_no_turkish_left(self) -> None:
        names = ("Borsa İstanbul", "VİOP")  # proper names keep their letters
        for sentence in self.texts_in(Lang.EN):
            plain = sentence
            for name in names:
                plain = plain.replace(name, "")
            assert not re.search(r"[çğıöşüÇĞİÖŞÜ]", plain), sentence
            assert "%" not in sentence or re.search(r"\d%", sentence), sentence

    def test_plain_english_wording(self) -> None:
        up = from_closes(rising())
        assert up
        with use_lang(Lang.EN):
            assert text.for_prices(up) == (
                "Gains dominate: the price is above its 20- and 50-day averages, rose 8.7% in the "
                "last month (a fast rise in a short time)."
            )
            assert text.for_fund(Trend.BEARISH, -0.048, -0.15, 0.08) == (
                "Its value has fallen in recent months: fell 4.8% in the last month, fell 15.0% "
                "in the last 3 months, rose 8.0% in the last year."
            )

    def test_plain_wording(self) -> None:
        up, down = from_closes(rising()), from_closes(rising(step=0.996))
        flat = from_closes([100.0] * 90)
        assert up
        assert down
        assert flat
        assert text.for_prices(up) == (
            "Yükseliş ağır basıyor: fiyat 20 ve 50 günlük ortalamasının üstünde, son 1 ayda %8,7 "
            "arttı (kısa sürede hızlı yükselmiş)."
        )
        assert "altında, son 1 ayda %8,1 azaldı (kısa sürede hızlı düşmüş)." in text.for_prices(
            down
        )
        assert text.for_prices(flat) == (
            "Belirgin bir yön yok: fiyat ve ortalamaları aynı yönü göstermiyor, son 1 ayda "
            "neredeyse hiç değişmedi."
        )
        assert text.for_fund(Trend.BEARISH, -0.048, -0.15, 0.08) == (
            "Değeri son aylarda azalmış: son 1 ayda %4,8 azaldı, son 3 ayda %15,0 azaldı, son 1 "
            "yılda %8,0 arttı."
        )
        assert text.for_fund(None, 0.1, None, None).startswith("Eğilim için yeterli")


def spark_row(symbol: str, **changes: Any) -> dict[str, Any]:
    day = 1_763_000_000  # 2025-11-13 in Istanbul
    meta = {
        "currency": "TRY",
        "exchangeTimezoneName": "Europe/Istanbul",
        "regularMarketPrice": 99.0,
        "regularMarketTime": day + 2 * 86_400,
        "regularMarketVolume": 123,
    } | changes.pop("meta", {})
    response = {
        "meta": meta,
        "timestamp": [day, day + 86_400, day + 2 * 86_400],
        "indicators": {"quote": [{"close": [97.0, 98.0, None]}]},
    } | changes
    return {"symbol": symbol, "response": [response]}


def spark(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"spark": {"result": list(rows), "error": None}}


class TestSpark:
    def test_market_price_fills_the_running_day(self) -> None:
        found = parse_spark(spark(spark_row("THYAO.IS")))["THYAO.IS"]
        assert [c for _, c in found.closes] == [97, 98, 99]
        assert (found.price, found.currency, found.volume) == (99, "TRY", 123)
        assert found.change_1d == pytest.approx(1 / 98)
        assert found.at.tzinfo is UTC

    def test_older_market_price_does_not_replace_a_later_close(self) -> None:
        row = spark_row("A", meta={"regularMarketTime": 1_763_000_000})
        assert [c for _, c in parse_spark(spark(row))["A"].closes] == [97, 98]

    def test_days_are_those_of_the_exchange(self) -> None:
        late = int(datetime(2026, 11, 19, 22, 30, tzinfo=UTC).timestamp())  # 01:30 in Istanbul
        row = spark_row(
            "A",
            meta={"regularMarketTime": late, "regularMarketPrice": None},
            timestamp=[late],
            indicators={"quote": [{"close": [5.0]}]},
        )
        assert parse_spark(spark(row))["A"].closes == ((date(2026, 11, 20), 5.0),)

    def test_unusable_rows_are_left_out(self) -> None:
        empty = spark_row("E", meta={"regularMarketPrice": None}, timestamp=None, indicators={})
        good = spark_row("G")
        found = parse_spark(
            spark(
                empty,
                {"symbol": "X"},
                {"symbol": "Y", "response": []},
                spark_row("Z", meta={"exchangeTimezoneName": "Nowhere/None"}),
                spark_row("W", meta={"regularMarketTime": None}),
                spark_row("N", indicators={"quote": [{"close": [-1, 0, float("nan")]}]}),
                good,
            )
        )
        assert set(found) == {"G", "N"}  # N: its market price is usable
        assert found["N"].change_1d is None

    @pytest.mark.parametrize("payload", [None, [], {}, {"spark": None}, "x"])
    def test_other_documents_are_refused(self, payload: object) -> None:
        with pytest.raises(ValueError, match="spark"):
            parse_spark(payload)

    def test_empty_answer(self) -> None:
        assert parse_spark({"spark": {"result": None}}) == {}


def fund_list_page(rows: list[dict[str, Any]]) -> str:
    stream = json.dumps({"initialFundListingData": rows}, ensure_ascii=False, separators=(",", ":"))
    return f"<script>self.__next_f.push([1,{json.dumps(stream)}])</script>"


def fund_row(code: str, **changes: Any) -> dict[str, Any]:
    return {
        "fonKodu": code,
        "fonUnvan": f"{code} PORTFÖY FONU",
        "fonTurAciklama": "Hisse Senedi Şemsiye Fonu",
        "tefasDurum": True,
        "getiri1a": 2.5,
        "getiri3a": 6.0,
        "getiri1y": 30.0,
    } | changes


def filler() -> list[dict[str, Any]]:
    return [fund_row(f"{i:03d}") for i in range(MIN_FUNDS)]


class TestFundList:
    def test_funds_traded_on_tefas(self) -> None:
        rows = [
            *filler(),
            fund_row("ZZZ", getiri1a=-4.8, getiri3a=-95.8, getiri1y=None),
            fund_row("AAA"),
            fund_row("OFF", tefasDurum=False),
            fund_row("TOOLONG"),
            fund_row("NON", fonUnvan=None),
            "junk",
        ]
        found = parse_fund_list(fund_list_page(rows))  # type: ignore[arg-type]
        assert len(found) == MIN_FUNDS + 2
        assert [f.code for f in found] == sorted(f.code for f in found)
        by_code = {f.code: f for f in found}
        assert by_code["AAA"].return_1m == pytest.approx(0.025)
        # A unit split is not a loss of 95,8 %.
        assert (by_code["ZZZ"].return_3m, by_code["ZZZ"].return_1y) == (None, None)

    @pytest.mark.parametrize("html", ["", "<html></html>", fund_list_page([fund_row("AAA")])])
    def test_implausible_lists_are_refused(self, html: str) -> None:
        with pytest.raises(ValueError, match="funds"):
            parse_fund_list(html)

    def test_price_of_the_fund_page(self) -> None:
        page = parse_fund_page(fund_page(), "AFT")
        assert page.price == pytest.approx(0.784879)
        assert page.change_1d == pytest.approx(-0.086434)


class TestLists:
    def test_us_stocks(self) -> None:
        stocks = us_stocks()
        assert len(stocks) > 1000
        assert len({s.code for s in stocks}) == len(stocks)
        # What the rest of the app follows keeps its symbol.
        listed = {s.symbol.canonical for s in stocks}
        assert listed >= {s for s in US_NAMES if s.partition(":")[2] in {x.code for x in stocks}}

    def test_every_code_of_a_bist_company_is_listed(self) -> None:
        directory = BistDirectory.from_kap_rows(
            [
                {"stockCode": "KRDMA, KRDMB, KRDMD", "mkkMemberOid": "1", "kapMemberTitle": "K"},
                {"stockCode": "ACSEL", "mkkMemberOid": "2", "kapMemberTitle": "A"},
                {"stockCode": "THYAO", "mkkMemberOid": "3", "kapMemberTitle": "T"},
            ]
        )
        codes = [x.code for x in bist_stocks(directory)]
        assert codes == ["KRDMD", "THYAO", "ACSEL", "KRDMA", "KRDMB"]  # BIST 30 first

    def test_bist_directory_fixture(self) -> None:
        rows = load_json("kap_companies.json")
        codes = {x.code for x in bist_stocks(BistDirectory.from_kap_rows(rows))}
        assert {"GARAN", "AKMEN", "THYAO"} <= codes

    def test_leveraged_products(self) -> None:
        etfs = leveraged_etfs()
        assert {"TQQQ", "SQQQ", "SOXL", "UPRO", "UVXY"} <= {x.code for x in etfs}
        assert LEVERAGED["NASDAQ:TQQQ"].label == "3x Long"
        assert LEVERAGED["NASDAQ:SQQQ"].label == "3x Short"
        assert LEVERAGED["NYSE:UVXY"].label == "1,5x Long"
        assert "tersine" in LEVERAGED["NASDAQ:SQQQ"].description
        assert all(e.factor > 1 and parse_symbol(s).canonical == s for s, e in LEVERAGED.items())


class TestRates:
    def test_tcmb_sheet(self) -> None:
        xml = """<?xml version="1.0"?><Tarih_Date Tarih="20.11.2026">
            <Currency Kod="USD"><Unit>1</Unit><ForexBuying>50.4</ForexBuying></Currency>
            <Currency Kod="JPY"><Unit>100</Unit><ForexBuying>32.0</ForexBuying></Currency>
            <Currency Kod="EUR"><Unit>1</Unit><ForexBuying></ForexBuying></Currency>
            </Tarih_Date>"""
        sheet = parse_rates(xml.encode(), ("USD", "EUR", "CHF"))
        assert sheet.rates == {"USD": 50.4}
        assert sheet.date == date(2026, 11, 20)

    def test_gram_price(self) -> None:
        ounce = series([4000.0, 4100.0])
        usd = series([50.0, 51.0])
        gram = gram_series(ounce, usd)
        assert gram
        assert gram.price == pytest.approx(4100 * 51 / GRAMS_PER_OUNCE)
        assert gram.change_1d == pytest.approx(4100 * 51 / (4000 * 50) - 1)

    def test_gram_price_uses_the_current_rate_when_the_metal_rests(self) -> None:
        ounce = series([4000.0, 4100.0], NOW - timedelta(days=1))
        usd = series([50.0, 50.5, 51.0])
        gram = gram_series(ounce, usd)
        assert gram
        assert gram.price == pytest.approx(4100 * 51 / GRAMS_PER_OUNCE)
        assert gram.at == ounce.at

    def test_no_gram_price_without_a_rate_of_that_time(self) -> None:
        ounce = series([4000.0], NOW - timedelta(days=30))
        assert gram_series(ounce, series([50.0])) is None


class Source:
    batch_size = 3

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.known = {"AAA", "BBB", "CCC", "DDD"}

    async def stocks(self, symbols: Any) -> dict[Symbol, BulkSeries]:
        self.calls.append([s.code for s in symbols])
        return {s: series(rising()) for s in symbols if s.code in self.known}

    async def rates(self) -> dict[str, BulkSeries]:
        return {}


class TestBoard:
    async def test_batches_and_freshness(self) -> None:
        now = [datetime(2026, 11, 20, 9, 0, tzinfo=UTC)]  # Friday noon: BIST is open
        source = Source()
        board = SnapshotBoard(source, ttl=timedelta(minutes=15), clock=lambda: now[0])
        symbols = [parse_symbol(f"BIST:{c}") for c in ("AAA", "BBB", "CCC", "DDD", "XXXX")]
        await board.refresh(symbols, None)
        assert sorted(len(c) for c in source.calls) == [2, 3]
        assert isinstance(board.get(symbols[0]), Snapshot)
        assert board.untraded(symbols[4])

        source.calls.clear()
        await board.refresh(symbols, None)
        assert source.calls == []  # everything is fresh
        now[0] += timedelta(minutes=16)
        await board.refresh(symbols, None)
        assert sorted(c for call in source.calls for c in call) == ["AAA", "BBB", "CCC", "DDD"]

        source.calls.clear()
        now[0] += timedelta(hours=10)  # closed: once after the bell ...
        await board.refresh(symbols, None)
        assert len(source.calls) == 2
        source.calls.clear()
        now[0] += timedelta(hours=1)  # ... then rarely
        await board.refresh(symbols, None)
        assert source.calls == []

    async def test_a_price_survives_a_gap_in_the_source(self) -> None:
        now = [datetime(2026, 11, 20, 9, 0, tzinfo=UTC)]
        source = Source()
        board = SnapshotBoard(source, ttl=timedelta(minutes=15), clock=lambda: now[0])
        symbol = parse_symbol("BIST:AAA")
        await board.refresh([symbol], None)
        source.known.clear()
        now[0] += timedelta(hours=1)
        await board.refresh([symbol], None)
        assert board.get(symbol) is not None
        assert not board.untraded(symbol)

    async def test_no_symbol_is_requested_twice_at_once(self) -> None:
        source = Source()
        board = SnapshotBoard(source, ttl=timedelta(minutes=15), clock=lambda: NOW)
        symbol = parse_symbol("BIST:AAA")
        await asyncio.gather(*(board.refresh([symbol], None) for _ in range(5)))
        assert source.calls == [["AAA"]]

    def test_closes_are_ordered(self) -> None:
        found = parse_spark(spark(spark_row("A")))["A"]
        assert all(a < b for (a, _), (b, _) in pairwise(found.closes))
