"""Curated US exchange-traded products with leverage (traded and priced on 2026-11-25).

Arca and Cboe listings are filed under NYSE: the app knows two US markets. Popular ones first.
"""

from dataclasses import dataclass
from typing import Literal

Side = Literal["long", "short"]


@dataclass(frozen=True, slots=True)
class LeveragedEtf:
    symbol: str
    name: str
    factor: float
    side: Side
    underlying: str

    @property
    def label(self) -> str:
        return f"{self.factor:g}x {'Long' if self.side == 'long' else 'Short'}".replace(".", ",")

    @property
    def description(self) -> str:
        factor = f"{self.factor:g}".replace(".", ",")
        if self.side == "long":
            return f"{self.underlying}: günlük hareketin yaklaşık {factor} katını hedefler."
        return f"{self.underlying}: günlük hareketin tersine, yaklaşık {factor} katını hedefler."


def _etf(
    symbol: str, name: str, factor: float, side: Side, underlying: str
) -> tuple[str, LeveragedEtf]:
    return symbol, LeveragedEtf(symbol, name, factor, side, underlying)


SEMI, NDX, SPX, R2K = "Yarı iletken hisseleri", "Nasdaq-100", "S&P 500", "Russell 2000"
TECH, FIN, BIO, DOW = "Teknoloji hisseleri", "Finans hisseleri", "Biyoteknoloji hisseleri", "Dow 30"
VIX, BOND, CHINA = "VIX vadeli işlemleri", "20+ yıl vadeli ABD tahvili", "Büyük Çin hisseleri"
GOLD, SILVER, MINERS = "Altın", "Gümüş", "Altın madencileri"
OIL, GAS, KOREA = "Ham petrol", "Doğal gaz", "Güney Kore hisseleri"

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
        _etf("NYSE:NAIL", "Direxion Daily Homebuilders & Supplies Bull 3X", 3, "long", "Konut"),
        _etf("NYSE:DPST", "Direxion Daily Regional Banks Bull 3X", 3, "long", "Bölge bankaları"),
        _etf("NYSE:DFEN", "Direxion Daily Aerospace & Defense Bull 3X", 3, "long", "Savunma"),
        _etf("NYSE:QLD", "ProShares Ultra QQQ", 2, "long", NDX),
        _etf("NYSE:QID", "ProShares UltraShort QQQ", 2, "short", NDX),
        _etf("NYSE:SSO", "ProShares Ultra S&P500", 2, "long", SPX),
        _etf("NYSE:SDS", "ProShares UltraShort S&P500", 2, "short", SPX),
        _etf("NASDAQ:NVDL", "GraniteShares 2x Long NVDA Daily", 2, "long", "NVIDIA hissesi"),
        _etf("NASDAQ:TSLL", "Direxion Daily TSLA Bull 2X", 2, "long", "Tesla hissesi"),
        _etf("NASDAQ:TSLQ", "Tradr 2X Short TSLA Daily", 2, "short", "Tesla hissesi"),
        _etf("NASDAQ:AMDL", "GraniteShares 2x Long AMD Daily", 2, "long", "AMD hissesi"),
        _etf("NASDAQ:AAPU", "Direxion Daily AAPL Bull 2X", 2, "long", "Apple hissesi"),
        _etf("NASDAQ:AMZU", "Direxion Daily AMZN Bull 2X", 2, "long", "Amazon hissesi"),
        _etf("NASDAQ:MSFU", "Direxion Daily MSFT Bull 2X", 2, "long", "Microsoft hissesi"),
        _etf("NASDAQ:GGLL", "Direxion Daily GOOGL Bull 2X", 2, "long", "Alphabet hissesi"),
        _etf("NASDAQ:METU", "Direxion Daily META Bull 2X", 2, "long", "Meta hissesi"),
        _etf("NASDAQ:CONL", "GraniteShares 2x Long COIN Daily", 2, "long", "Coinbase hissesi"),
        _etf("NASDAQ:MSTX", "Defiance Daily Target 2X Long MSTR", 2, "long", "Strategy hissesi"),
        _etf("NYSE:MSTZ", "T-Rex 2X Inverse MSTR Daily Target", 2, "short", "Strategy hissesi"),
        _etf("NYSE:BITX", "2x Bitcoin Strategy ETF", 2, "long", "Bitcoin vadeli işlemleri"),
        _etf("NYSE:ETHU", "2x Ether ETF", 2, "long", "Ether vadeli işlemleri"),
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

RISK_WARNING = (
    "Yüksek risk: Kaldıraç günlük hareketi büyütür; birkaç günde büyük kayıp oluşabilir. Bu "
    "ürünler günlük hedefle kurulur: daha uzun sürede getirileri, endeksin hareketi ile çarpanın "
    "sonucundan belirgin biçimde sapabilir."
)
BIST_LEVERAGE_INFO = (
    "Borsa İstanbul'da kaldıraç VİOP (vadeli işlem ve opsiyon) ile varantlarda bulunur. VİOP'ta "
    "teminatla işlem yapılır ve zarar yatırılan tutarı aşabilir; varantlar vade sonunda değersiz "
    "kalabilir. Uygulamanın fiyat kaynakları bu ürünleri kapsamadığı için burada listelenmezler; "
    "ayrıntılar için aracı kurumunuza ve Borsa İstanbul'un sayfalarına bakın."
)
