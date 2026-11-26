"""Groups material news and disclosures about one asset into stories. Pure functions (no I/O, no
clock, no LLM).

Outlets repeat each other and report what a disclosure said, so the number of texts says little.
Two items belong to the same story when they are at most WINDOW apart and
  - their titles share most of their words and no differing figures, or
  - one is a disclosure, the other a report of the same topic within REPORT_WINDOW, or
  - they are in different languages, appeared within REPORT_WINDOW and share financial terms,
    figures or names (`crosslingual.py`): a Turkish and an English report of one event.
An item joins the story it matches best, if it matches a third of that story's recent items: one
loosely related title does not chain two stories together, yet a story can develop over days.

NewsFlow describes the last WINDOW. It is context like the other layers (ADR 0002, 0015): nothing
shows that it predicts prices, and it does not enter the score.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from app.news.crosslingual import EventFeatures, same_event
from app.news.crosslingual import features as event_features
from app.news.normalize import fold, tokens

WINDOW = timedelta(hours=72)
REPORT_WINDOW = timedelta(hours=24)  # how soon outlets report a disclosure
LINKED = 1 / 3  # share of a story's recent items that a new item has to match
SIMILARITY = 0.6  # shared words / words of the shorter title
MIN_SHARED = 3  # words
STEM = 5  # characters: Turkish suffixes differ between titles
DAY = timedelta(hours=24)
DAYS = 3
DIRECTED = 0.15  # |score| above which a story has a direction (as in the report's label)
SHRINK = 1.0  # weight of "nothing happens": one story never gives a full momentum
IMPORTANCE_WEIGHT = {"low": 0.5, "medium": 1.0, "high": 1.5}

Direction = Literal["bullish", "neutral", "bearish"]

_STOP = frozenset(
    {"acikl", "bildi", "bir", "bu", "da", "daha", "de", "durum", "en", "gore", "hakki", "hisse"}
    | {"icin", "ile", "ilisk", "kadar", "olan", "oldu", "olara", "ozel", "sirke", "son", "ve"}
    | {"veya", "yeni", "yil", "yilin", "yuzde", "the", "to", "of", "in", "on", "for", "and"}
    | {"its", "is", "with", "what", "why", "how", "did", "this", "that", "are", "was", "after"}
    | {"stock", "share", "moved", "move", "today", "news", "lower", "highe"}
)
# Topic of a title (folded stems). Titles without one are only compared by their words.
_TOPICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("buyback", ("geri alim", "geri alin", "pay geri", "buyback")),
    ("dividend", ("temettu", "kar payi", "dividend")),
    ("capital", ("bedelsiz", "bedelli", "sermaye art", "sermaye azal", "kayitli sermaye")),
    ("earnings", ("bilanco", "finansal rapor", "net kar", "net zarar", "ceyrek", "earnings")),
    ("contract", ("yeni is iliski", "sozlesme", "ihale", "siparis", "anlasma")),
    ("deal", ("pay devri", "satin al", "birlesme", "devralma", "pay alim satim", "duran varlik")),
    ("legal", ("dava", "ceza", "sorusturma", "lawsuit")),
)


@dataclass(frozen=True, slots=True)
class StoryItem:
    """A news item scored as financially material."""

    id: str
    kind: str
    title: str
    detail: str | None  # disclosures: their summary, since titles repeat the subject
    published_at: datetime
    score: float
    confidence: float
    importance: str
    language: str = ""  # "tr" | "en"; empty: unknown, compared by words only

    @property
    def is_kap(self) -> bool:
        return self.kind == "kap_disclosure"

    @property
    def weight(self) -> float:
        return self.confidence * IMPORTANCE_WEIGHT.get(self.importance, 1.0)


@dataclass(frozen=True, slots=True)
class Story:
    items: tuple[StoryItem, ...]  # oldest first
    lead: StoryItem  # the disclosure, otherwise the heaviest item
    score: float  # weighted mean: copies do not add up
    weight: float  # of the heaviest item

    @property
    def started_at(self) -> datetime:
        return self.items[0].published_at

    @property
    def updated_at(self) -> datetime:
        return self.items[-1].published_at

    @property
    def direction(self) -> Direction:
        return direction_of(self.score)


@dataclass(frozen=True, slots=True)
class NewsFlow:
    item_count: int
    story_count: int
    momentum: float | None  # [-1, 1], None without material news
    direction: Direction | None
    streak_days: int  # consecutive 24-hour blocks with new stories in that direction
    stories: tuple[Story, ...]  # weightiest first


def direction_of(score: float) -> Direction:
    return "bullish" if score > DIRECTED else "bearish" if score < -DIRECTED else "neutral"


# ── similarity ───────────────────────────────────────────
@dataclass(frozen=True, slots=True)
class _Features:
    words: frozenset[str]
    figures: frozenset[str]
    topic: str | None
    event: EventFeatures


_FIGURE = re.compile(r"\d{2,}")
# Dates (folded) distinguish nothing: a programme reports every day.
_DATE = re.compile(
    r"\b(\d{1,2} \d{1,2} (19|20)\d\d|\d{1,2} (ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos"
    r"|eylul|ekim|kasim|aralik)( (19|20)\d\d)?|(19|20)\d\d)\b"
)


def _features(item: StoryItem, ignore: frozenset[str], names: frozenset[str]) -> _Features:
    # "ŞİRKET A.Ş. — Konu": the company is the same for every item
    title = item.title.split(" — ", 1)[-1] if item.is_kap else item.title
    text = f"{title} {item.detail or ''}" if item.is_kap else title
    folded = _DATE.sub(" ", fold(text)).split()
    stems = {w[:STEM] for w in folded if len(w) > 1 and not w.isdigit()}
    line = " " + " ".join(folded)
    topic = next((name for name, keys in _TOPICS if any(f" {k}" in line for k in keys)), None)
    return _Features(
        words=frozenset(stems - _STOP - ignore),
        figures=frozenset(w for w in folded if _FIGURE.fullmatch(w)),
        topic=topic,
        event=event_features(text, item.language, names),
    )


def _similar(a: _Features, b: _Features) -> bool:
    if a.figures and b.figures and not a.figures & b.figures:
        return False  # two contracts, two trades
    shared = len(a.words & b.words)
    shorter = min(len(a.words), len(b.words))
    return shared >= MIN_SHARED and shared / shorter >= SIMILARITY


def _same_story(a: StoryItem, fa: _Features, b: StoryItem, fb: _Features) -> bool:
    apart = abs(a.published_at - b.published_at)
    if apart > WINDOW:
        return False
    if a.is_kap != b.is_kap and fa.topic is not None and fa.topic == fb.topic:
        return apart <= REPORT_WINDOW or _similar(fa, fb)
    if a.language and b.language and a.language != b.language:
        return apart <= REPORT_WINDOW and same_event(fa.event, fb.event)
    return _similar(fa, fb)


# ── grouping ─────────────────────────────────────────────
def cluster(items: Sequence[StoryItem], *, names: Collection[str] = ()) -> list[Story]:
    """Stories, oldest first. `names`: words of the company's name (they connect nothing)."""
    ordered = sorted(items, key=lambda i: (i.published_at, i.id))
    words = frozenset(t for name in names for t in tokens(name))
    ignore = frozenset(t[:STEM] for t in words)
    features = [_features(i, ignore, words) for i in ordered]
    groups: list[list[int]] = []
    for j, item in enumerate(ordered):
        best: tuple[float, list[int]] | None = None
        for group in groups:
            recent = [i for i in group if item.published_at - ordered[i].published_at <= WINDOW]
            hits = sum(_same_story(ordered[i], features[i], item, features[j]) for i in recent)
            share = hits / len(recent) if recent else 0.0
            if share >= LINKED and (best is None or share > best[0]):
                best = share, group
        if best is None:
            groups.append([j])
        else:
            best[1].append(j)
    return [_story([ordered[i] for i in g]) for g in groups]


def _story(items: list[StoryItem]) -> Story:
    lead = min(items, key=lambda i: (not i.is_kap, -i.weight, i.published_at, i.id))
    total = sum(i.weight for i in items)
    score = sum(i.weight * i.score for i in items) / total if total > 0 else 0.0
    return Story(tuple(items), lead, round(score, 4), max(i.weight for i in items))


# ── flow of the last 72 hours ────────────────────────────
def news_flow(
    items: Sequence[StoryItem], *, now: datetime, names: Collection[str] = ()
) -> NewsFlow:
    recent = [i for i in items if timedelta(0) <= now - i.published_at <= WINDOW]
    stories = cluster(recent, names=names)
    if not stories:
        return NewsFlow(0, 0, None, None, 0, ())
    total = sum(s.weight for s in stories)
    mean = sum(s.weight * s.score for s in stories) / (total + SHRINK)
    direction = direction_of(sum(s.weight * s.score for s in stories) / total if total else 0.0)
    streak = _streak(stories, direction, now)
    # A single day of news counts a third: momentum is what builds up over days.
    momentum = mean * max(streak, 1) / DAYS
    ranked = sorted(stories, key=lambda s: (-s.weight, -abs(s.score), s.started_at, s.lead.id))
    return NewsFlow(
        item_count=len(recent),
        story_count=len(stories),
        momentum=round(max(-1.0, min(1.0, momentum)), 4),
        direction=direction,
        streak_days=streak,
        stories=tuple(ranked),
    )


def _streak(stories: Sequence[Story], direction: Direction, now: datetime) -> int:
    """Longest run of 24-hour blocks in which a story of this direction began. A copy on the next
    day belongs to its story and does not prolong the run."""
    if direction == "neutral":
        return 0
    days = {
        min(int((now - s.started_at) / DAY), DAYS - 1) for s in stories if s.direction == direction
    }
    longest = run = 0
    for day in range(DAYS):
        run = run + 1 if day in days else 0
        longest = max(longest, run)
    return longest
