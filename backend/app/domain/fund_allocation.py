"""Groups the asset types TEFAS publishes (about 60) into a few plain ones. Pure."""

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

MAX_GROUPS = 5  # more are merged into "other"
# Published shares are rounded to 0.01; a sum further off means that rows are missing.
SUM_RANGE = (0.95, 1.05)


class AssetKind(StrEnum):
    EQUITY = "equity"
    FOREIGN_EQUITY = "foreign_equity"
    GOVERNMENT_DEBT = "government_debt"
    CORPORATE_DEBT = "corporate_debt"
    FOREIGN_DEBT = "foreign_debt"
    LEASE_CERTIFICATE = "lease_certificate"
    MONEY_MARKET = "money_market"
    DEPOSIT = "deposit"
    PRECIOUS_METAL = "precious_metal"
    FUND = "fund"
    REAL_ASSET = "real_asset"
    DERIVATIVE = "derivative"
    OTHER = "other"


LABELS: dict[AssetKind, str] = {
    AssetKind.EQUITY: "Hisse senedi",
    AssetKind.FOREIGN_EQUITY: "Yabancı hisse",
    AssetKind.GOVERNMENT_DEBT: "Kamu borçlanma (tahvil, bono)",
    AssetKind.CORPORATE_DEBT: "Özel sektör borçlanma",
    AssetKind.FOREIGN_DEBT: "Yabancı borçlanma",
    AssetKind.LEASE_CERTIFICATE: "Kira sertifikası",
    AssetKind.MONEY_MARKET: "Repo ve para piyasası",
    AssetKind.DEPOSIT: "Mevduat ve katılma hesabı",
    AssetKind.PRECIOUS_METAL: "Kıymetli maden",
    AssetKind.FUND: "Yatırım fonu payları",
    AssetKind.REAL_ASSET: "Gayrimenkul ve girişim",
    AssetKind.DERIVATIVE: "Türev ve teminat",
    AssetKind.OTHER: "Diğer",
}

# First match wins. Types that can be public or private (Eurobonds) stay in "other".
_RULES: tuple[tuple[str, AssetKind], ...] = (
    ("kıymetli maden", AssetKind.PRECIOUS_METAL),
    ("yabancı hisse", AssetKind.FOREIGN_EQUITY),
    ("hisse senedi", AssetKind.EQUITY),
    ("kira sertifika", AssetKind.LEASE_CERTIFICATE),
    ("mevduat", AssetKind.DEPOSIT),
    ("katılma hesabı", AssetKind.DEPOSIT),
    ("katılım hesabı", AssetKind.DEPOSIT),
    ("fonları", AssetKind.FUND),
    ("fon katılma", AssetKind.FUND),
    ("yabancı kamu", AssetKind.FOREIGN_DEBT),
    ("yabancı özel", AssetKind.FOREIGN_DEBT),
    ("yabancı borçlanma", AssetKind.FOREIGN_DEBT),
    ("özel sektör", AssetKind.CORPORATE_DEBT),
    ("finansman bonosu", AssetKind.CORPORATE_DEBT),
    ("banka bonosu", AssetKind.CORPORATE_DEBT),
    ("varlığa dayalı", AssetKind.CORPORATE_DEBT),
    ("devlet tahvili", AssetKind.GOVERNMENT_DEBT),
    ("hazine bonosu", AssetKind.GOVERNMENT_DEBT),
    ("kamu", AssetKind.GOVERNMENT_DEBT),
    ("repo", AssetKind.MONEY_MARKET),
    ("para piyasası", AssetKind.MONEY_MARKET),
    ("taahhütlü işlem", AssetKind.MONEY_MARKET),
    ("gayrimenkul", AssetKind.REAL_ASSET),
    ("gayrı menkul", AssetKind.REAL_ASSET),
    ("girişim sermayesi", AssetKind.REAL_ASSET),
    ("türev", AssetKind.DERIVATIVE),
    ("vadeli işlem", AssetKind.DERIVATIVE),
)


@dataclass(frozen=True, slots=True)
class Share:
    kind: AssetKind
    weight: float  # share of the fund; negative for borrowed money (repo)


def classify(published: str) -> AssetKind:
    text = published.replace("İ", "i").replace("I", "ı").lower()
    return next((kind for key, kind in _RULES if key in text), AssetKind.OTHER)


def group(rows: Sequence[tuple[str, float]]) -> list[Share] | None:
    """Largest first, "other" last. None when the rows cannot be the whole fund."""
    if not rows:
        return None
    sums: defaultdict[AssetKind, float] = defaultdict(float)
    for published, weight in rows:
        if not math.isfinite(weight):
            return None
        sums[classify(published)] += weight
    if not SUM_RANGE[0] <= sum(sums.values()) <= SUM_RANGE[1]:
        return None
    named: list[AssetKind] = sorted(
        (k for k, w in sums.items() if k is not AssetKind.OTHER and round(w, 6)),
        key=lambda k: -sums[k],
    )
    keep = MAX_GROUPS if len(named) + bool(sums[AssetKind.OTHER]) <= MAX_GROUPS else MAX_GROUPS - 1
    for kind in named[keep:]:
        sums[AssetKind.OTHER] += sums[kind]
    kinds = named[:keep]
    if round(sums[AssetKind.OTHER], 6):
        kinds.append(AssetKind.OTHER)
    return [Share(kind=k, weight=round(sums[k], 6)) for k in kinds]
