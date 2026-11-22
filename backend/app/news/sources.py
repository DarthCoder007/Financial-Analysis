"""RSS source catalogue (verified reachable on 2026-11-22).

`symbol_template` feeds are per-ticker: `{ticker}` is replaced with the provider ticker and
every item is tagged with that symbol (match="source").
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

    @property
    def is_per_symbol(self) -> bool:
        return "{ticker}" in self.url


GENERAL_FEEDS: tuple[FeedSource, ...] = (
    # Türkiye — ekonomi / piyasalar
    FeedSource("bloomberght", "Bloomberg HT", "https://www.bloomberght.com/rss", "TR", "tr"),
    FeedSource("dunya", "Dünya", "https://www.dunya.com/rss", "TR", "tr"),
    FeedSource(
        "investing_tr", "Investing.com TR", "https://tr.investing.com/rss/news_25.rss", "TR", "tr"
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
    # Global / US markets
    FeedSource(
        "cnbc_markets",
        "CNBC Markets",
        "https://www.cnbc.com/id/10001147/device/rss/rss.html",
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
