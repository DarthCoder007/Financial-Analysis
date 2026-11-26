"""Whether a Turkish and an English report tell the same event. Pure functions (no I/O, no LLM).

Global companies are covered by Turkish outlets and English wires on the same day; their titles
share almost no words, so the word overlap of `stories.py` keeps them apart and one event counts
twice in the news score. Two items of different languages describe one event when they appeared
within REPORT_WINDOW of each other, give no conflicting figures, and share enough of
  - canonical financial terms (a small bilingual table: "temettü" = "dividend"),
  - figures read in their own language ("127 milyon dolar" = "$127 million", "%5,2" = "5.2%"),
  - literal names that both languages write the same way ("Blackwell", "OpenAI").
Price moves ("yükseldi", "rose") are not terms: they say nothing about which event it was.
"""

import re
from dataclasses import dataclass

from app.news.normalize import fold

SHARED_EVIDENCE = 2  # terms + names in common
MIN_NAME = 4  # letters of a literal name
SHORT_STEM = 3  # stems up to this length match whole words only

# canonical term -> folded Turkish and English stems (matched at a word start)
TERMS: dict[str, tuple[str, ...]] = {
    "dividend": ("temettu", "kar payi", "dividend"),
    "buyback": ("geri alim", "pay geri", "buyback", "repurchase"),
    "earnings": ("bilanco", "ceyrek", "finansal sonuc", "earnings", "quarterly result"),
    "revenue": ("gelir", "hasilat", "ciro", "revenue", "sales"),
    "profit": ("net kar", "karini", "kar acikla", "profit", "net income"),
    "loss": ("zarar", "net loss"),
    "guidance": ("tahmin", "beklenti", "guidance", "forecast", "outlook"),
    "record": ("rekor", "record"),
    "acquisition": ("satin al", "devral", "acquir", "takeover", "to buy"),
    "merger": ("birlesme", "merger", "merge"),
    "stake": ("hisse sat", "pay sat", "stake"),
    "contract": ("sozlesme", "anlasma", "contract", "agreement", "deal"),
    "order": ("siparis", "order"),
    "partnership": ("ortaklik", "is birligi", "isbirligi", "partner"),
    "launch": ("tanitti", "tanitim", "lansman", "piyasaya sur", "launch", "unveil"),
    "chip": ("cip", "chip", "semiconductor", "yari iletken"),
    "ai": ("yapay zeka", "ai", "artificial intelligence"),
    "export": ("ihracat", "export"),
    "restriction": ("kisitlama", "kisit", "yasak", "restrict", "curb", "ban"),
    "tariff": ("gumruk", "tarife", "tariff"),
    "lawsuit": ("dava", "lawsuit", "sue", "court"),
    "probe": ("sorusturma", "inceleme", "probe", "investigation"),
    "fine": ("ceza", "fine", "penalt"),
    "approval": ("onay", "approv"),
    "downgrade": ("not indirim", "notunu dusur", "downgrad"),
    "upgrade": ("not artir", "notunu yuksel", "upgrad"),
    "rating": ("kredi not", "rating"),
    "target": ("hedef fiyat", "price target", "target price"),
    "split": ("bolunme", "stock split", "split"),
    "layoff": ("isten cikar", "isci cikar", "layoff", "job cut"),
    "ceo": ("ceo", "genel mudur", "icra kurulu baskan", "chief executive"),
    "resign": ("istifa", "resign", "step down", "steps down"),
    "delivery": ("teslimat", "deliver"),
    "recall": ("geri cagir", "recall"),
    "ipo": ("halka arz", "ipo"),
    "sp": ("s p", "standard poor"),
    "moodys": ("moody",),
    "fitch": ("fitch",),
    "fed": ("fed",),
    "sec": ("sec", "spk"),
    "fda": ("fda",),
    "china": ("cin", "china", "chinese"),
    "eu": ("avrupa birligi", "ab", "european union", "eu"),
}
# Words both languages use, or that only tie a title to the company or the market.
_COMMON = frozenset(
    {"hisse", "hisseleri", "share", "shares", "stock", "stocks", "borsa", "market", "piyasa"}
    | {"yatirimci", "investor", "investors", "analist", "analyst", "analysts", "nasdaq", "nyse"}
    | {"dolar", "dollar", "milyon", "million", "milyar", "billion", "yuzde", "percent", "inc"}
    | {"corp", "said", "says", "with", "from", "that", "this", "will", "after", "about", "over"}
    | {"into", "amid", "new", "yeni", "icin", "gore", "olarak", "kadar", "daha", "sonra", "ile"}
    | {"report", "reports", "haber", "news", "update", "today", "bugun", "week", "hafta"}
)
_DATE = re.compile(
    r"\b(\d{1,2}[./]\d{1,2}[./](19|20)\d\d|(19|20)\d\d)\b"
    r"|\b\d{1,2} (ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik"
    r"|january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\b",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"(?:%\s?(\d[\d.,]*))|(?:(\d[\d.,]*)\s?(?:%|percent|yüzde))", re.IGNORECASE)
_NUMBER = re.compile(r"(\d[\d.,]*)\s*([A-Za-zçğıöşüÇĞİÖŞÜ]+)?")
_SCALE = {
    "bin": 1e3,
    "thousand": 1e3,
    "k": 1e3,
    "milyon": 1e6,
    "million": 1e6,
    "mn": 1e6,
    "m": 1e6,
    "milyar": 1e9,
    "billion": 1e9,
    "bn": 1e9,
    "b": 1e9,
    "trilyon": 1e12,
    "trillion": 1e12,
    "tn": 1e12,
}


@dataclass(frozen=True, slots=True)
class EventFeatures:
    terms: frozenset[str]
    figures: frozenset[str]
    names: frozenset[str]


def _value(token: str, lang: str) -> float | None:
    """'1.250,5' in Turkish, '1,250.5' in English (unknown language: English)."""
    token = token.strip(".,")
    turkish = lang == "tr"
    token = token.replace(".", "").replace(",", ".") if turkish else token.replace(",", "")
    if token.count(".") > 1:
        return None
    try:
        return float(token)
    except ValueError:
        return None


def figures(text: str, lang: str) -> frozenset[str]:
    """Percentages and amounts (with their scale); small counts and dates say too little."""
    plain = _DATE.sub(" ", text)
    found: set[str] = set()
    for match in _PERCENT.finditer(plain):
        value = _value(match.group(1) or match.group(2), lang)
        if value is not None:
            found.add(f"pct:{value:g}")
    plain = _PERCENT.sub(" ", plain)
    for match in _NUMBER.finditer(plain):
        value = _value(match.group(1), lang)
        if value is None:
            continue
        scale = _SCALE.get((match.group(2) or "").lower(), 1.0)
        if scale == 1.0 and value < 10:
            continue  # "3 şirket", "2 yeni model"
        found.add(f"num:{value * scale:.6g}")
    return frozenset(found)


def _has(line: str, stem: str) -> bool:
    """At a word start; a short stem only as a whole word ("ai" is not "aile")."""
    return f" {stem} " in line if len(stem) <= SHORT_STEM else f" {stem}" in line


_LONG_STEMS = tuple(s for stems in TERMS.values() for s in stems if len(s) > SHORT_STEM)


def features(text: str, lang: str, ignore: frozenset[str] = frozenset()) -> EventFeatures:
    """`ignore`: folded words of the company's own name (every item has them)."""
    folded = fold(text)
    line = f" {folded} "
    terms = frozenset(name for name, stems in TERMS.items() if any(_has(line, s) for s in stems))
    words = {w for w in folded.split() if len(w) >= MIN_NAME and not w.isdigit()}
    names = frozenset(w for w in words - _COMMON - ignore if not w.startswith(_LONG_STEMS))
    return EventFeatures(terms=terms, figures=figures(text, lang), names=names)


def same_event(a: EventFeatures, b: EventFeatures) -> bool:
    """Items of two languages, close in time (the caller checks the time)."""
    if a.figures and b.figures and not a.figures & b.figures:
        return False  # two different amounts: two events
    evidence = len(a.terms & b.terms) + len(a.names & b.names)
    if a.figures & b.figures:
        return evidence >= 1
    return evidence >= SHARED_EVIDENCE
