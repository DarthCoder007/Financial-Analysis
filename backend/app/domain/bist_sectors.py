"""BIST sector index of a company, from the sector İş Yatırım publishes for it. Pure.

Every sector names its own index first and the main group index after it (Borsa İstanbul's
grouping: industrials, services, financials, technology). The first one with a usable price
history is compared; a company with no matching sector keeps the BIST 100 comparison only.

Checked 2026-11-26 on Yahoo Finance: only XU100, XBANK and XUSIN have a daily history; the other
indices have the last session only and are skipped until a source publishes them.
"""

from dataclasses import dataclass

from app.core.language import Localized
from app.news.normalize import fold

L = Localized


@dataclass(frozen=True, slots=True)
class SectorIndex:
    code: str  # "XBANK" (symbol "BIST:XBANK")
    name: Localized


INDICES: dict[str, SectorIndex] = {
    i.code: i
    for i in (
        SectorIndex("XBANK", L("BIST Banka", "BIST Banks")),
        SectorIndex("XUSIN", L("BIST Sınai", "BIST Industrials")),
        SectorIndex("XUMAL", L("BIST Mali", "BIST Financials")),
        SectorIndex("XUHIZ", L("BIST Hizmetler", "BIST Services")),
        SectorIndex("XUTEK", L("BIST Teknoloji", "BIST Technology")),
        SectorIndex("XHOLD", L("BIST Holding ve Yatırım", "BIST Holding and Investment")),
        SectorIndex("XELKT", L("BIST Elektrik", "BIST Electricity")),
        SectorIndex("XGMYO", L("BIST GYO", "BIST Real Estate Investment Trusts")),
        SectorIndex("XULAS", L("BIST Ulaştırma", "BIST Transportation")),
        SectorIndex("XKMYA", L("BIST Kimya Petrol Plastik", "BIST Chemicals, Petroleum, Plastics")),
        SectorIndex("XMANA", L("BIST Metal Ana", "BIST Basic Metals")),
        SectorIndex("XGIDA", L("BIST Gıda İçecek", "BIST Food, Beverages")),
        SectorIndex("XILTM", L("BIST İletişim", "BIST Telecommunications")),
        SectorIndex("XINSA", L("BIST İnşaat", "BIST Construction")),
        SectorIndex("XSGRT", L("BIST Sigorta", "BIST Insurance")),
        SectorIndex("XTRZM", L("BIST Turizm", "BIST Tourism")),
        SectorIndex("XTCRT", L("BIST Ticaret", "BIST Wholesale and Retail Trade")),
        SectorIndex("XBLSM", L("BIST Bilişim", "BIST Information Technology")),
        SectorIndex("XMESY", L("BIST Metal Eşya Makine", "BIST Metal Products, Machinery")),
        SectorIndex("XTAST", L("BIST Taş Toprak", "BIST Non-Metal Mineral Products")),
        SectorIndex("XKAGT", L("BIST Orman Kağıt Basım", "BIST Wood, Paper, Printing")),
        SectorIndex("XTEKS", L("BIST Tekstil Deri", "BIST Textile, Leather")),
        SectorIndex("XFINK", L("BIST Fin. Kiralama Faktoring", "BIST Leasing, Factoring")),
        SectorIndex("XAKUR", L("BIST Aracı Kurumlar", "BIST Brokerage Houses")),
        SectorIndex("XYORT", L("BIST Yatırım Ortaklıkları", "BIST Investment Trusts")),
        SectorIndex("XSPOR", L("BIST Spor", "BIST Sports")),
        SectorIndex("XMADN", L("BIST Madencilik", "BIST Mining")),
    )
}

_IND, _SRV, _FIN, _TEC = "XUSIN", "XUHIZ", "XUMAL", "XUTEK"
# İş Yatırım's sector names (2026-11-26, 53 names) -> indices to try, in order.
_BY_SECTOR: dict[str, tuple[str, ...]] = {
    "Bankacılık": ("XBANK", _FIN),
    "Holdingler": ("XHOLD", _FIN),
    "GYO": ("XGMYO", _FIN),
    "Yatırım Ortaklıkları": ("XYORT", _FIN),
    "Sigorta": ("XSGRT", _FIN),
    "Fin.Kiralama ve Faktoring": ("XFINK", _FIN),
    "Aracı Kurumlar": ("XAKUR", _FIN),
    "Varlık Yönetim": (_FIN,),
    "Teknoloji": ("XBLSM", _TEC),
    "Savunma": (_TEC,),
    "İletişim Cihazları": (_TEC,),
    "Gıda": ("XGIDA", _IND),
    "Meşrubat / İçecek": ("XGIDA", _IND),
    "Hayvancılık": ("XGIDA", _IND),
    "Kimyasal Ürün": ("XKMYA", _IND),
    "Boya": ("XKMYA", _IND),
    "Tarım Kimyasalları": ("XKMYA", _IND),
    "Petrol": ("XKMYA", _IND),
    "Otomotiv Lastiği": ("XKMYA", _IND),
    "Demir-Çelik Temel": ("XMANA", _IND),
    "Demir-Çelik Döküm": ("XMANA", _IND),
    "Otomotiv": ("XMESY", _IND),
    "Otomotiv Parçası": ("XMESY", _IND),
    "Dayanıklı Tüketim": ("XMESY", _IND),
    "Endüstriyel Makine -Teçhizat Üretim": ("XMESY", _IND),
    "Elektrik Enerji Ürt.Teçh/Tesis Kurulum": ("XMESY", _IND),
    "Kablo": ("XMESY", _IND),
    "İnşaat Malzemeleri": ("XTAST", _IND),
    "Çimento": ("XTAST", _IND),
    "Seramik": ("XTAST", _IND),
    "Cam": ("XTAST", _IND),
    "Kağıt Ürünleri": ("XKAGT", _IND),
    "Kırtasiye": ("XKAGT", _IND),
    "Mobilya": (_IND,),
    "Tekstil Entegre": ("XTEKS", _IND),
    "Endüstriyel Tekstil": ("XTEKS", _IND),
    "Deri Giyim": ("XTEKS", _IND),
    "Madencilik": ("XMADN",),
    "Elektrik Üretim": ("XELKT", _SRV),
    "Elektrik - Doğalgaz Dağıtım": ("XELKT", _SRV),
    "Ulaştırma-Lojistik": ("XULAS", _SRV),
    "Havayolları ve Hizm.": ("XULAS", _SRV),
    "Turizm": ("XTRZM", _SRV),
    "Eğlence Hizmetleri": ("XTRZM", _SRV),
    "Perakande - Ticaret": ("XTCRT", _SRV),
    "Bilgisayar Toptancılığı": ("XTCRT", _SRV),
    "Pazarlama": ("XTCRT", _SRV),
    "İletişim": ("XILTM", _SRV),
    "İnşaat- Taahhüt": ("XINSA", _SRV),
    "Spor": ("XSPOR", _SRV),
    # "Sağlık ve İlaç", "Medya", "Diğer": spread over several groups, no index
}
_FOLDED = {fold(name): codes for name, codes in _BY_SECTOR.items()}


def sector_indices(sector: str | None) -> tuple[SectorIndex, ...]:
    """Indices to try for a published sector name, most specific first; empty when none fits."""
    if not sector:
        return ()
    return tuple(INDICES[code] for code in _FOLDED.get(fold(sector), ()))
