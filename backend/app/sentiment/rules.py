"""Deterministic pre-filter (rules.v1): obvious non-material items never reach the LLM.

- Routine KAP administrative notices (SPK trading-ban lists, share-type conversions, platform
  announcements, general information form updates).
- Listed sports clubs: match/transfer chatter with no financial wording.

Anything not caught here goes to the LLM, whose prompt applies the same materiality rules with
more nuance (e.g. a disclosed transfer fee *is* material).
"""

from dataclasses import dataclass

from app.db.models import NewsItemRow
from app.news.normalize import fold

RULES_VERSION = "rules.v1"

SPORTS_CLUBS = frozenset({"BIST:BJKAS", "BIST:FENER", "BIST:GSRAY", "BIST:TSPOR"})

_KAP_ADMIN_SUBJECTS = (
    "spk islem yasagi",
    "borsada islem goren tipe donusum",
    "kamuyu aydinlatma platformu duyurusu",
    "sirket genel bilgi formu",
)
_SPORT_WORDS = frozenset(
    [
        "mac",
        "maci",
        "macta",
        "mactan",
        "gol",
        "golu",
        "goller",
        "golcu",
        "derbi",
        "derbiye",
        "lig",
        "ligi",
        "liginde",
        "puan",
        "transfer",
        "transferi",
        "direktor",
        "sakat",
        "sakatlik",
        "kadro",
        "deplasman",
        "fikstur",
        "hakem",
        "futbolcu",
        "forvet",
        "kaleci",
        "galibiyet",
        "maglubiyet",
        "beraberlik",
        "skor",
        "sampiyonlar",
        "avrupa",
        "konferans",
        "kanalda",
        "kacta",
        "antrenman",
        "taraftar",
        "stadyum",
    ]
)
_FINANCE_WORDS = frozenset(
    [
        "kap",
        "gelir",
        "geliri",
        "hasilat",
        "bilanco",
        "kar",
        "zarar",
        "borc",
        "borcu",
        "sermaye",
        "temettu",
        "sponsor",
        "sponsorluk",
        "yayin",
        "hisse",
        "hisseleri",
        "bedelli",
        "kredi",
        "finansal",
        "butce",
        "mali",
        "milyon",
        "milyar",
        "euro",
        "dolar",
        "tl",
        "ucret",
        "bonservis",
        "gelirleri",
        "halka",
        "arz",
        "yapilandirma",
    ]
)


@dataclass(frozen=True, slots=True)
class RuleJudgement:
    reason: str
    label: str = "neutral"
    score: float = 0.0
    confidence: float = 0.9
    material: bool = False


def rule_judgement(row: NewsItemRow) -> RuleJudgement | None:
    if row.kind == "kap_disclosure":
        subject = fold(row.category or "")
        if any(subject.startswith(s) for s in _KAP_ADMIN_SUBJECTS):
            return RuleJudgement(
                reason="Rutin KAP idari duyurusu; şirket için finansal etkisi yok."
            )
        return None

    symbols = {s.symbol for s in row.symbols}
    if symbols and symbols <= SPORTS_CLUBS:
        words = set(fold(f"{row.title} {row.summary or ''}").split())
        if words & _SPORT_WORDS and not words & _FINANCE_WORDS:
            return RuleJudgement(
                reason="Maç/transfer haberi; kulübün finansallarına doğrudan etkisi yok."
            )
    return None
