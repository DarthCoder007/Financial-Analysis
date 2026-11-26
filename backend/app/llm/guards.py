"""Output guardrails for LLM-written analytical text.

1. `forbidden_phrases`: investment-advice / certainty wording (folded, diacritic-insensitive).
2. `unsupported_numbers`: every number in the text must already exist in the input context
   (the "numbers come from code" rule) — catches invented price targets and percentages.
"""

import re
from collections.abc import Iterable

from app.core.disclaimer import FORBIDDEN_PHRASES_TR
from app.news.normalize import fold

# Folded (lowercase, diacritics removed) phrases; matched on word boundaries.
_FORBIDDEN = tuple(
    dict.fromkeys(
        [fold(p) for p in FORBIDDEN_PHRASES_TR]
        + [
            "tavsiye ederim",
            "tavsiye edilir",
            "oneririm",
            "oneririz",
            "oneriyoruz",
            "satin alin",
            "satin alinmali",
            "hemen alin",
            "hemen satin",
            "simdi alin",
            "almalisiniz",
            "satmalisiniz",
            "alim firsati",
            "firsati kacirmayin",
            "kacirmayin",
            "hedef fiyat",
            "fiyat hedefi",
            "hedef fiyati",
            "garanti",
            "garantili",
            "kesin getiri",
            "kesinlikle yukselecek",
            "kesinlikle dusecek",
            "pozisyon acin",
            "portfoyunuze ekleyin",
            "buy now",
            "you should buy",
            "you should sell",
            "strong buy",
            "strong sell",
            "price target",
            "target price",
            "guaranteed",
            "we recommend",
            "i recommend",
        ]
    )
)
_FORBIDDEN_RE = [(p, re.compile(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])")) for p in _FORBIDDEN]
# Proper names containing a forbidden word (removed before matching).
_EXEMPT = ("garanti bbva", "garanti bankasi", "garanti yatirim", "garanti emeklilik")

# Predictions, price targets and opportunity wording (folded text), for texts that describe the
# present only.
_PREDICTION = re.compile(
    r"\b(firsat\w*|hedef fiyat\w*|fiyat hedef\w*"
    r"|(yuksel|dus|art|azal|cik|in|gerile|toparlan|surdur|kazan|kaybed)\w{0,3}"
    r"(ecek|acak)\w*)\b"
    r"|\b(opportunit\w*|price targets?|target prices?"
    r"|(will|is set to|is going to|is expected to)\s+(rise|fall|climb|drop|gain|lose|increase"
    r"|decrease|rally|surge|recover|rebound|boost|lift|weigh|pressure|hurt|benefit)\w*)\b"
)

_SENTENCE_END = re.compile(r"[.!?…](?=\s|$)")
_ABBREVIATIONS = re.compile(r"\b(a\.\s?ş\.|a\.\s?o\.|t\.\s?a\.\s?ş\.|inc\.|corp\.|co\.|vb\.)", re.I)

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
ALWAYS_ALLOWED = frozenset(float(i) for i in range(11))  # "3 senaryo", "1-4 hafta"...


def forbidden_phrases(text: str) -> list[str]:
    folded = fold(text)
    for name in _EXEMPT:
        folded = folded.replace(name, " ")
    return [p for p, rx in _FORBIDDEN_RE if rx.search(folded)]


def predictions(text: str) -> list[str]:
    return [m.group(0) for m in _PREDICTION.finditer(fold(text))]


def sentence_count(text: str) -> int:
    return len(_SENTENCE_END.findall(_ABBREVIATIONS.sub("", text)))


def _readings(token: str) -> set[float]:
    """Possible values of a numeric token under Turkish (1.234,5) and English (1,234.5) styles."""
    out: set[float] = set()
    for candidate in (
        token.replace(".", "").replace(",", "."),  # TR: '.' thousands, ',' decimal
        token.replace(",", ""),  # EN: ',' thousands, '.' decimal
        token.replace(",", "."),  # single-separator decimal either way
    ):
        try:
            out.add(round(float(candidate), 9))
        except ValueError:
            continue
    return out


def allowed_numbers(context: Iterable[str]) -> frozenset[float]:
    values: set[float] = set(ALWAYS_ALLOWED)
    for text in context:
        for token in _NUMBER_RE.findall(text):
            values |= _readings(token)
    return frozenset(values)


def unsupported_numbers(text: str, allowed: frozenset[float]) -> list[str]:
    return [tok for tok in _NUMBER_RE.findall(text) if not (_readings(tok) & allowed)]


# Chart structures are found by code: a text may only name one that is in its input.
_BETWEEN = (
    r"(?:\s+(?:rsi|macd|histogram\w*|momentum|fiyat|teknik|gunluk|bir|ve|14"
    r"|price|technical|daily|a|an|and|the))*"
)
_STRUCTURES = {
    "pozitif uyumsuzluk": re.compile(
        rf"\b(pozitif|boga)\w*{_BETWEEN}\s+uyumsuzlu\w*|\b(bullish|positive){_BETWEEN}\s+divergence"
    ),
    "negatif uyumsuzluk": re.compile(
        rf"\b(negatif|ayi)\w*{_BETWEEN}\s+uyumsuzlu\w*|\b(bearish|negative){_BETWEEN}\s+divergence"
    ),
    "sıkışma": re.compile(r"\bsikisma\w*|\bsqueeze\b"),
    "tepki yükselişi": re.compile(
        r"\btepki (yuksel|alim)\w*|\bboga tuza\w*|\bbull trap|\brelief rall\w*"
    ),
}


def unsupported_structures(text: str, context: str) -> list[str]:
    """Named chart structures that the input does not contain."""
    said, given = fold(text), fold(context)
    return [name for name, rx in _STRUCTURES.items() if rx.search(said) and not rx.search(given)]


def check_text(text: str, allowed: frozenset[float]) -> list[str]:
    """Human-readable violations (empty list = text passes)."""
    problems = [f"yasaklı ifade: '{p}'" for p in forbidden_phrases(text)]
    problems += [f"girdide olmayan sayı: '{n}'" for n in unsupported_numbers(text, allowed)]
    return problems
