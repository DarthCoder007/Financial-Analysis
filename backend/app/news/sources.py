"""RSS source catalogue (verified reachable on 2026-11-22, extended on 2026-11-26).

`symbol_template` feeds are per-ticker: `{ticker}` is replaced with the provider ticker and
every item is tagged with that symbol (match="source").

Left out on purpose (2026-11-26): Reuters (no public feed since 2020; its wires arrive through
Investing.com), Yahoo Finance's general feed (404; the per-ticker feed works), Bigpara (403),
Midas (an education blog, not news), MarketWatch "pulse"/"realtime" (stale for months), the FT and
WSJ (paywalled), Seeking Alpha articles (opinion; its news feed is used) and Investing.com TR
company news (almost only small foreign companies).
"""

from dataclasses import dataclass

from app.news.types import Region
from app.schemas.common import Market


@dataclass(frozen=True, slots=True)
class FeedSource:
    key: str
    name: str
    url: str
    region: Region
    language: str
    markets: frozenset[Market] = frozenset()  # for per-ticker feeds: which markets they cover
    ticker_tags: bool = False  # the feed's categories are the tickers an item is about

    @property
    def is_per_symbol(self) -> bool:
        return "{ticker}" in self.url


GENERAL_FEEDS: tuple[FeedSource, ...] = (
    # Türkiye — ekonomi / piyasalar / TCMB ve enflasyon gündemi
    FeedSource("bloomberght", "Bloomberg HT", "https://www.bloomberght.com/rss", "TR", "tr"),
    FeedSource("dunya", "Dünya", "https://www.dunya.com/rss", "TR", "tr"),
    FeedSource(
        "investing_tr", "Investing.com TR", "https://tr.investing.com/rss/news_25.rss", "TR", "tr"
    ),
    FeedSource(
        "investing_tr_economy",
        "Investing.com TR Ekonomi",
        "https://tr.investing.com/rss/news_14.rss",
        "TR",
        "tr",
    ),
    FeedSource(
        "investing_tr_indicators",
        "Investing.com TR Göstergeler",
        "https://tr.investing.com/rss/news_95.rss",
        "TR",
        "tr",
    ),
    FeedSource(
        "aa_ekonomi",
        "Anadolu Ajansı Ekonomi",
        "https://www.aa.com.tr/tr/rss/default?cat=ekonomi",
        "TR",
        "tr",
    ),
    FeedSource("ekonomim", "Ekonomim", "https://www.ekonomim.com/rss", "TR", "tr"),
    FeedSource(
        "haberturk_ekonomi",
        "Habertürk Ekonomi",
        "https://www.haberturk.com/rss/ekonomi.xml",
        "TR",
        "tr",
    ),
    FeedSource("foreks", "Foreks", "https://www.foreks.com/rss/", "TR", "tr"),
    # US markets, the Fed, technology
    FeedSource(
        "cnbc_markets",
        "CNBC Markets",
        "https://www.cnbc.com/id/10001147/device/rss/rss.html",
        "US",
        "en",
    ),
    FeedSource(
        "cnbc_economy",
        "CNBC Economy",
        "https://www.cnbc.com/id/20910258/device/rss/rss.html",
        "US",
        "en",
    ),
    FeedSource(
        "cnbc_earnings",
        "CNBC Earnings",
        "https://www.cnbc.com/id/15839135/device/rss/rss.html",
        "US",
        "en",
    ),
    FeedSource(
        "cnbc_tech",
        "CNBC Technology",
        "https://www.cnbc.com/id/19854910/device/rss/rss.html",
        "US",
        "en",
    ),
    FeedSource(
        "marketwatch",
        "MarketWatch",
        "https://feeds.content.dowjones.io/public/rss/mw_topstories",
        "US",
        "en",
    ),
    FeedSource(
        "investing_us",
        "Investing.com",
        "https://www.investing.com/rss/news_25.rss",
        "US",
        "en",
    ),
    FeedSource(
        "investing_us_economy",
        "Investing.com Economy",
        "https://www.investing.com/rss/news_14.rss",
        "US",
        "en",
    ),
    FeedSource(
        "seekingalpha",
        "Seeking Alpha",
        "https://seekingalpha.com/market_currents.xml",
        "US",
        "en",
        ticker_tags=True,
    ),
    FeedSource(
        "fed_monetary",
        "Federal Reserve",
        "https://www.federalreserve.gov/feeds/press_monetary.xml",
        "US",
        "en",
    ),
)

_US = frozenset({Market.NASDAQ, Market.NYSE})

SYMBOL_FEEDS: tuple[FeedSource, ...] = (
    FeedSource(
        "yahoo_finance",
        "Yahoo Finance",
        "https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US",
        "US",
        "en",
        _US,
    ),
    FeedSource(
        "nasdaq",
        "Nasdaq",
        "https://www.nasdaq.com/feed/rssoutbound?symbol={ticker}",
        "US",
        "en",
        _US,
    ),
)
