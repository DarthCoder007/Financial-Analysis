"""Curated US exchange-traded products with leverage (traded and priced on 2026-11-25).

Arca and Cboe listings are filed under NYSE: the app knows two US markets. Popular ones first.
"""

from dataclasses import dataclass
from typing import Literal

from app.core.language import Lang, Localized, current_lang, pick

Side = Literal["long", "short"]


@dataclass(frozen=True, slots=True)
class LeveragedEtf:
    symbol: str
    name: str
    factor: float
    side: Side
    underlying: Localized

    @property
    def label(self) -> str:
        return f"{self._factor()}x {'Long' if self.side == 'long' else 'Short'}"

    @property
    def description(self) -> str:
        """In the language of the request."""
        factor, underlying = self._factor(), self.underlying.get()
        if self.side == "long":
            return pick(
                f"{underlying}: günlük hareketin yaklaşık {factor} katını hedefler.",
                f"{underlying}: aims for about {factor} times the daily move.",
            )
        return pick(
            f"{underlying}: günlük hareketin tersine, yaklaşık {factor} katını hedefler.",
            f"{underlying}: aims for about {factor} times the opposite of the daily move.",
        )

    def _factor(self) -> str:
        factor = f"{self.factor:g}"
        return factor if current_lang() is Lang.EN else factor.replace(".", ",")


def _etf(
    symbol: str, name: str, factor: float, side: Side, underlying: Localized
) -> tuple[str, LeveragedEtf]:
    return symbol, LeveragedEtf(symbol, name, factor, side, underlying)


L = Localized
SEMI, NDX = L("Yarı iletken hisseleri", "Semiconductor stocks"), L("Nasdaq-100", "Nasdaq-100")
SPX, R2K = L("S&P 500", "S&P 500"), L("Russell 2000", "Russell 2000")
TECH, FIN = L("Teknoloji hisseleri", "Technology stocks"), L("Finans hisseleri", "Financial stocks")
BIO, DOW = L("Biyoteknoloji hisseleri", "Biotech stocks"), L("Dow 30", "Dow 30")
VIX = L("VIX vadeli işlemleri", "VIX futures")
BOND = L("20+ yıl vadeli ABD tahvili", "20+ year US Treasuries")
CHINA = L("Büyük Çin hisseleri", "Large Chinese stocks")
GOLD, SILVER, MINERS = (
    L("Altın", "Gold"),
    L("Gümüş", "Silver"),
    L("Altın madencileri", "Gold miners"),
)
OIL, GAS = L("Ham petrol", "Crude oil"), L("Doğal gaz", "Natural gas")
KOREA = L("Güney Kore hisseleri", "South Korean stocks")

LEVERAGED: dict[str, LeveragedEtf] = dict(
    (
        _etf("NASDAQ:TQQQ", "ProShares UltraPro QQQ", 3, "long", NDX),
        _etf("NASDAQ:SQQQ", "ProShares UltraPro Short QQQ", 3, "short", NDX),
        _etf("NYSE:SOXL", "Direxion Daily Semiconductor Bull 3X", 3, "long", SEMI),
        _etf("NYSE:SOXS", "Direxion Daily Semiconductor Bear 3X", 3, "short", SEMI),
        _etf("NYSE:UPRO", "ProShares UltraPro S&P500", 3, "long", SPX),
        _etf("NYSE:SPXU", "ProShares UltraPro Short S&P500", 3, "short", SPX),
        _etf("NYSE:UVXY", "ProShares Ultra VIX Short-Term Futures", 1.5, "long", VIX),
        _etf("NYSE:SPXL", "Direxion Daily S&P 500 Bull 3X", 3, "long", SPX),
        _etf("NYSE:SPXS", "Direxion Daily S&P 500 Bear 3X", 3, "short", SPX),
        _etf("NYSE:TNA", "Direxion Daily Small Cap Bull 3X", 3, "long", R2K),
        _etf("NYSE:TZA", "Direxion Daily Small Cap Bear 3X", 3, "short", R2K),
        _etf("NYSE:TECL", "Direxion Daily Technology Bull 3X", 3, "long", TECH),
        _etf("NYSE:TECS", "Direxion Daily Technology Bear 3X", 3, "short", TECH),
        _etf("NYSE:FAS", "Direxion Daily Financial Bull 3X", 3, "long", FIN),
        _etf("NYSE:FAZ", "Direxion Daily Financial Bear 3X", 3, "short", FIN),
        _etf("NYSE:LABU", "Direxion Daily S&P Biotech Bull 3X", 3, "long", BIO),
        _etf("NYSE:LABD", "Direxion Daily S&P Biotech Bear 3X", 3, "short", BIO),
        _etf("NYSE:UDOW", "ProShares UltraPro Dow30", 3, "long", DOW),
        _etf("NYSE:SDOW", "ProShares UltraPro Short Dow30", 3, "short", DOW),
        _etf("NYSE:TMF", "Direxion Daily 20+ Year Treasury Bull 3X", 3, "long", BOND),
        _etf("NYSE:TMV", "Direxion Daily 20+ Year Treasury Bear 3X", 3, "short", BOND),
        _etf("NYSE:YINN", "Direxion Daily FTSE China Bull 3X", 3, "long", CHINA),
        _etf("NYSE:YANG", "Direxion Daily FTSE China Bear 3X", 3, "short", CHINA),
        _etf("NYSE:KORU", "Direxion Daily South Korea Bull 3X", 3, "long", KOREA),
        _etf("NYSE:URTY", "ProShares UltraPro Russell2000", 3, "long", R2K),
        _etf("NYSE:SRTY", "ProShares UltraPro Short Russell2000", 3, "short", R2K),
        _etf(
            "NYSE:NAIL",
            "Direxion Daily Homebuilders & Supplies Bull 3X",
            3,
            "long",
            L("Konut", "Homebuilders"),
        ),
        _etf(
            "NYSE:DPST",
            "Direxion Daily Regional Banks Bull 3X",
            3,
            "long",
            L("Bölge bankaları", "Regional banks"),
        ),
        _etf(
            "NYSE:DFEN",
            "Direxion Daily Aerospace & Defense Bull 3X",
            3,
            "long",
            L("Savunma", "Aerospace and defence"),
        ),
        _etf("NYSE:QLD", "ProShares Ultra QQQ", 2, "long", NDX),
        _etf("NYSE:QID", "ProShares UltraShort QQQ", 2, "short", NDX),
        _etf("NYSE:SSO", "ProShares Ultra S&P500", 2, "long", SPX),
        _etf("NYSE:SDS", "ProShares UltraShort S&P500", 2, "short", SPX),
        _etf(
            "NASDAQ:NVDL",
            "GraniteShares 2x Long NVDA Daily",
            2,
            "long",
            L("NVIDIA hissesi", "NVIDIA stock"),
        ),
        _etf(
            "NASDAQ:TSLL",
            "Direxion Daily TSLA Bull 2X",
            2,
            "long",
            L("Tesla hissesi", "Tesla stock"),
        ),
        _etf(
            "NASDAQ:TSLQ",
            "Tradr 2X Short TSLA Daily",
            2,
            "short",
            L("Tesla hissesi", "Tesla stock"),
        ),
        _etf(
            "NASDAQ:AMDL",
            "GraniteShares 2x Long AMD Daily",
            2,
            "long",
            L("AMD hissesi", "AMD stock"),
        ),
        _etf(
            "NASDAQ:AAPU",
            "Direxion Daily AAPL Bull 2X",
            2,
            "long",
            L("Apple hissesi", "Apple stock"),
        ),
        _etf(
            "NASDAQ:AMZU",
            "Direxion Daily AMZN Bull 2X",
            2,
            "long",
            L("Amazon hissesi", "Amazon stock"),
        ),
        _etf(
            "NASDAQ:MSFU",
            "Direxion Daily MSFT Bull 2X",
            2,
            "long",
            L("Microsoft hissesi", "Microsoft stock"),
        ),
        _etf(
            "NASDAQ:GGLL",
            "Direxion Daily GOOGL Bull 2X",
            2,
            "long",
            L("Alphabet hissesi", "Alphabet stock"),
        ),
        _etf(
            "NASDAQ:METU", "Direxion Daily META Bull 2X", 2, "long", L("Meta hissesi", "Meta stock")
        ),
        _etf(
            "NASDAQ:CONL",
            "GraniteShares 2x Long COIN Daily",
            2,
            "long",
            L("Coinbase hissesi", "Coinbase stock"),
        ),
        _etf(
            "NASDAQ:MSTX",
            "Defiance Daily Target 2X Long MSTR",
            2,
            "long",
            L("Strategy hissesi", "Strategy stock"),
        ),
        _etf(
            "NYSE:MSTZ",
            "T-Rex 2X Inverse MSTR Daily Target",
            2,
            "short",
            L("Strategy hissesi", "Strategy stock"),
        ),
        _etf(
            "NYSE:BITX",
            "2x Bitcoin Strategy ETF",
            2,
            "long",
            L("Bitcoin vadeli işlemleri", "Bitcoin futures"),
        ),
        _etf("NYSE:ETHU", "2x Ether ETF", 2, "long", L("Ether vadeli işlemleri", "Ether futures")),
        _etf("NYSE:UVIX", "2x Long VIX Futures ETF", 2, "long", VIX),
        _etf("NYSE:UGL", "ProShares Ultra Gold", 2, "long", GOLD),
        _etf("NYSE:GLL", "ProShares UltraShort Gold", 2, "short", GOLD),
        _etf("NYSE:AGQ", "ProShares Ultra Silver", 2, "long", SILVER),
        _etf("NYSE:ZSL", "ProShares UltraShort Silver", 2, "short", SILVER),
        _etf("NYSE:NUGT", "Direxion Daily Gold Miners Bull 2X", 2, "long", MINERS),
        _etf("NYSE:DUST", "Direxion Daily Gold Miners Bear 2X", 2, "short", MINERS),
        _etf("NYSE:UCO", "ProShares Ultra Bloomberg Crude Oil", 2, "long", OIL),
        _etf("NYSE:SCO", "ProShares UltraShort Bloomberg Crude Oil", 2, "short", OIL),
        _etf("NYSE:BOIL", "ProShares Ultra Bloomberg Natural Gas", 2, "long", GAS),
        _etf("NYSE:KOLD", "ProShares UltraShort Bloomberg Natural Gas", 2, "short", GAS),
    )
)

RISK_WARNING = Localized(
    "Yüksek risk: Kaldıraç günlük hareketi büyütür; birkaç günde büyük kayıp oluşabilir. Bu "
    "ürünler günlük hedefle kurulur: daha uzun sürede getirileri, endeksin hareketi ile çarpanın "
    "sonucundan belirgin biçimde sapabilir.",
    "High risk: leverage magnifies the daily move; large losses can build up in a few days. These "
    "products are built around a daily target: over longer periods their returns can differ "
    "markedly from the index move times the multiplier.",
)
BIST_LEVERAGE_INFO = Localized(
    "Borsa İstanbul'da kaldıraç VİOP (vadeli işlem ve opsiyon) ile varantlarda bulunur. VİOP'ta "
    "teminatla işlem yapılır ve zarar yatırılan tutarı aşabilir; varantlar vade sonunda değersiz "
    "kalabilir. Uygulamanın fiyat kaynakları bu ürünleri kapsamadığı için burada listelenmezler; "
    "ayrıntılar için aracı kurumunuza ve Borsa İstanbul'un sayfalarına bakın.",
    "On Borsa İstanbul, leverage comes through VİOP (futures and options) and warrants. VİOP is "
    "traded on margin and losses can exceed the amount put in; warrants can expire worthless. The "
    "app's price sources do not cover these products, so they are not listed here; see your "
    "broker and Borsa İstanbul's pages for details.",
)
