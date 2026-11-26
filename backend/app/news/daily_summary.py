"""Daily news summary of the assets on one watchlist (floating button on the home screen).

Code chooses the items (last 24 hours, tagged with a watched asset, not scored as noise, about at
most a few companies) and writes a fixed-wording summary. Claude Haiku may rewrite it as at most
four short bullets; a guard keeps the fixed wording when a rule breaks, the daily budget is spent or
the model is off. Only codes, headlines and short summaries go to the model: no owner, device,
quantity or cost. The result is cached by the items it is made of, so a list that did not change is
not written twice.
"""

import asyncio
import html
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import structlog
from pydantic import BaseModel

from app.core.config import Settings
from app.core.disclaimer import get_disclaimer
from app.core.language import Localized, current_lang, pick
from app.db.models import NewsItemRow
from app.domain.symbols import parse_symbol
from app.llm.budget import quota_blocked, quota_scope
from app.llm.client import LLMError, StructuredLLM
from app.llm.guards import allowed_numbers, check_text, predictions
from app.llm.templates import load_prompt
from app.news.collectors.kap import BROADCAST_THRESHOLD
from app.news.normalize import dedup_title, fold
from app.news.repository import NewsRepository
from app.schemas.common import Market
from app.schemas.news import SummaryBullet, SummarySource, WatchlistDailySummary
from app.watchlist import WatchlistRepository

log = structlog.get_logger(__name__)

PROMPT_VERSION = "watchlist_summary.v1"


def prompt_version() -> str:
    """The prompt in the request language: the English one carries the same rules."""
    return pick(PROMPT_VERSION, f"{PROMPT_VERSION}.en")


WINDOW = timedelta(hours=24)
MAX_ITEMS = 12
MAX_ITEMS_PER_ASSET = 4  # one busy asset must not crowd the others out of the input
MAX_BULLETS_PER_ASSET = 2
MAX_BULLETS = 4
MAX_CHARS = 200
MAX_MENTIONS_NEWS = 3  # a roundup of many companies tells little about each
FALLBACK_TTL_SECONDS = 300  # retry the model sooner after a failure
TZ_TR = ZoneInfo("Europe/Istanbul")

EMPTY_MESSAGE = Localized(
    "Bugün favori varlıklarınız için öne çıkan yeni bir haber akışı bulunmuyor.",
    "No notable new stories about your favourite assets today.",
)
NO_WATCHLIST_MESSAGE = Localized(
    "Takip listenizde varlık yok. Bir hisse veya fon ekleyince günlük haber özeti burada görünür.",
    "Your watchlist is empty. Add a stock or fund and the daily news summary shows up here.",
)
FUND_NOTE = Localized(
    "TEFAS fonları için haber akışı yayımlanmadığından "
    "özet yalnızca hisselerin haberlerinden oluşur.",
    "TEFAS funds publish no news, so the summary covers the news of stocks only.",
)

FallbackReason = Literal[
    "no_api_key", "llm_disabled", "llm_error", "guard_rejected", "budget_exhausted", "user_quota"
]
_LINK = re.compile(r"https?://|www\.|<|>")


@dataclass(frozen=True, slots=True)
class Item:
    ref: str  # n1, n2 ... (what the model cites)
    id: str
    symbol: str
    kind: Literal["news", "kap_disclosure"]
    title: str
    subject: str | None  # KAP subject
    summary: str | None
    sentiment: str
    language: str
    source_name: str
    url: str
    published_at: datetime

    @property
    def code(self) -> str:
        return self.symbol.split(":", 1)[1]


@dataclass(slots=True)
class _Cached:
    expires_at: datetime
    value: WatchlistDailySummary


@dataclass(slots=True)
class _DailyCount:
    day: date | None = None
    calls: int = 0


def _weight(row: NewsItemRow) -> tuple[int, float]:
    kap = row.kind == "kap_disclosure"
    material = row.sentiment_material is True
    first = 3 if kap and row.importance == "high" else 2 if kap else 1 if material else 0
    return first, abs(row.sentiment_score or 0.0) if material else 0.0


def pick_items(
    rows: Sequence[tuple[str, NewsItemRow]], mentions: dict[str, int], summaries: dict[str, str]
) -> list[Item]:
    """The weightiest items, newest first within the same weight; one per story. Pure."""
    seen_ids: set[str] = set()
    seen_titles: set[tuple[str, str]] = set()
    candidates: list[tuple[str, NewsItemRow]] = []
    for symbol, row in rows:
        limit = BROADCAST_THRESHOLD if row.kind == "kap_disclosure" else MAX_MENTIONS_NEWS
        story = (symbol, dedup_title(row.title))
        if row.id in seen_ids or story in seen_titles or mentions.get(row.id, 1) > limit:
            continue
        seen_ids.add(row.id)
        seen_titles.add(story)
        candidates.append((symbol, row))
    ranked = sorted(
        range(len(candidates)),
        key=lambda i: (*(-w for w in _weight(candidates[i][1])), i),  # input is newest first
    )
    per_asset: dict[str, int] = {}
    order: list[int] = []
    for i in ranked:
        symbol = candidates[i][0]
        if per_asset.get(symbol, 0) < MAX_ITEMS_PER_ASSET and len(order) < MAX_ITEMS:
            per_asset[symbol] = per_asset.get(symbol, 0) + 1
            order.append(i)
    chosen = [
        candidates[i]
        for i in sorted(order, key=lambda i: candidates[i][1].published_at, reverse=True)
    ]
    return [
        Item(
            ref=f"n{n}",
            id=row.id,
            symbol=symbol,
            kind="kap_disclosure" if row.kind == "kap_disclosure" else "news",
            title=row.title,
            subject=row.category if row.kind == "kap_disclosure" else None,
            summary=summaries.get(row.id) or row.summary,
            sentiment=(row.sentiment_label or "unscored")
            if row.sentiment_scored_at
            else "unscored",
            language=row.language,
            source_name=row.source_name,
            url=row.url,
            published_at=row.published_at,
        )
        for n, (symbol, row) in enumerate(chosen, 1)
    ]


def _short(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip(" ,.;:-—") + "…"


def template_bullets(items: Sequence[Item]) -> list[SummaryBullet]:
    """Fixed wording: one bullet per asset, the weightiest first (input order). Pure."""
    by_symbol: dict[str, list[Item]] = {}
    for item in items:
        by_symbol.setdefault(item.symbol, []).append(item)
    ranked = sorted(by_symbol.items(), key=lambda kv: -len(kv[1]))[:MAX_BULLETS]
    bullets = []
    for symbol, found in ranked:
        lead = next((i for i in found if i.kind == "kap_disclosure"), found[0])
        code = lead.code
        if lead.kind == "kap_disclosure":
            subject = _short(lead.subject or lead.title, 110)
            text = pick(
                f"{code}, KAP'ta yeni bildirim yayımladı: {subject}.",
                f"{code} published a new KAP disclosure: {subject}.",
            )
        else:
            title = _short(lead.title, 120)
            text = pick(
                f"{code} hakkında {lead.source_name}: {title}",
                f"{lead.source_name} on {code}: {title}",
            )
        if len(found) > 1:
            more = len(found) - 1
            text += pick(f" (+{more} gelişme daha)", f" (+{more} more)")
        bullets.append(SummaryBullet(text=text, symbols=[symbol]))
    return bullets


def render_items(items: Sequence[Item]) -> list[str]:
    lines = []
    for i in items:
        body = i.title if not i.summary else f"{i.title} | {_short(i.summary, 300)}"
        kind = "kap" if i.kind == "kap_disclosure" else "news"
        lines.append(
            f'<news ref="{i.ref}" code="{i.code}" kind="{kind}" sentiment="{i.sentiment}" '
            f'lang="{i.language}">{html.escape(body, quote=False)}</news>'
        )
    return lines


class _BulletOut(BaseModel):
    text: str
    ids: list[str]


class SummaryOut(BaseModel):
    bullets: list[_BulletOut]


def problems(out: SummaryOut, items: Sequence[Item]) -> list[str]:
    """Rule violations of the model's text (empty: it passes). Pure."""
    by_ref = {i.ref: i for i in items}
    allowed = allowed_numbers(render_items(items))  # exactly what the model saw
    found: list[str] = []
    if not 1 <= len(out.bullets) <= min(MAX_BULLETS, len(items)):
        found.append(f"madde sayısı: {len(out.bullets)}")
    for bullet in out.bullets:
        text = " ".join(bullet.text.split())
        cited = [by_ref[r] for r in bullet.ids if r in by_ref]
        if not cited or len(cited) != len(bullet.ids):
            found.append("bilinmeyen kaynak")
            continue
        found += check_text(text, allowed)
        found += [f"öngörü ifadesi: '{p}'" for p in predictions(text)]
        if not text or len(text) > MAX_CHARS:
            found.append("uzunluk")
        if _LINK.search(text) or "!" in text or "?" in text:
            found.append("bağlantı, etiket veya ünlem")
        if re.search(r"\bn\d+\b", text):
            found.append("kaynak kimliği metinde")
        words = f" {fold(text)} "
        if not any(f" {fold(i.code)} " in words for i in cited):
            found.append("varlık kodu yok")
    if len({fold(b.text) for b in out.bullets}) != len(out.bullets):
        found.append("tekrar")
    per_asset = Counter(
        s for b in out.bullets for s in {by_ref[r].symbol for r in b.ids if r in by_ref}
    )
    crowded = [s for s, n in per_asset.items() if n > MAX_BULLETS_PER_ASSET]
    if crowded and len({i.symbol for i in items}) > 1:
        found.append(f"aynı varlığa fazla madde: {', '.join(sorted(crowded))}")
    return found


def to_bullets(out: SummaryOut, items: Sequence[Item]) -> list[SummaryBullet]:
    by_ref = {i.ref: i for i in items}
    bullets = []
    for b in out.bullets:
        symbols = list(dict.fromkeys(by_ref[r].symbol for r in b.ids))
        bullets.append(SummaryBullet(text=" ".join(b.text.split()), symbols=symbols))
    return bullets


@dataclass(slots=True)
class _Locks:
    by_key: dict[tuple[object, ...], asyncio.Lock] = field(default_factory=dict)

    def get(self, key: tuple[object, ...]) -> asyncio.Lock:
        if len(self.by_key) > 1000:
            self.by_key = {k: v for k, v in self.by_key.items() if v.locked()}
        return self.by_key.setdefault(key, asyncio.Lock())


class WatchlistSummaryService:
    def __init__(
        self,
        *,
        watchlist: WatchlistRepository,
        news: NewsRepository,
        llm: StructuredLLM | None,
        settings: Settings,
        clock: Callable[[], datetime],
    ) -> None:
        self._watchlist = watchlist
        self._news = news
        self._llm = llm
        self._settings = settings
        self._clock = clock
        self._cache: dict[tuple[object, ...], _Cached] = {}
        self._locks = _Locks()
        self._count = _DailyCount()

    async def summary(self, owner: str) -> WatchlistDailySummary:
        now = self._clock()
        symbols = sorted({r.symbol for r in await self._watchlist.list_items(owner)})
        if not symbols:
            return self._result("no_watchlist", [], [], now, message=NO_WATCHLIST_MESSAGE.get())
        has_funds = any(parse_symbol(s).market is Market.TEFAS for s in symbols)
        rows = await self._news.recent_items(symbols, since=now - WINDOW)
        mentions = await self._news.mention_counts([r.id for _, r in rows])
        kap_ids = [r.id for _, r in rows if r.kind == "kap_disclosure"]
        details = await self._news.details(kap_ids)
        impacts = {k: d.impact_summary for k, d in details.items() if d.impact_summary}
        items = pick_items(rows, mentions, impacts)
        note = FUND_NOTE.get() if has_funds else None
        if not items:
            return self._result("empty", [], [], now, message=EMPTY_MESSAGE.get(), note=note)

        key = (current_lang().value, tuple(symbols), tuple(i.id for i in items))
        async with self._locks.get(key):
            cached = self._cache.get(key)
            if cached and cached.expires_at > now:
                return cached.value
            with quota_scope(owner):
                bullets, reason = await self._write(items)
            value = self._result(
                "ready", bullets, items, now, note=note, ai=reason is None, reason=reason
            )
            if reason == "user_quota":  # another reader of the same list may still have AI
                return value
            ttl = self._settings.watchlist_summary_cache_ttl_seconds
            if reason in ("llm_error", "budget_exhausted"):
                ttl = min(ttl, FALLBACK_TTL_SECONDS)
            self._remember(key, value, now + timedelta(seconds=ttl))
            return value

    def _remember(
        self, key: tuple[object, ...], value: WatchlistDailySummary, until: datetime
    ) -> None:
        if len(self._cache) > 500:
            now = self._clock()
            self._cache = {k: v for k, v in self._cache.items() if v.expires_at > now}
        self._cache[key] = _Cached(until, value)

    async def _write(self, items: list[Item]) -> tuple[list[SummaryBullet], FallbackReason | None]:
        template = template_bullets(items)
        if not self._settings.watchlist_summary_llm_enabled:
            return template, "llm_disabled"
        if self._llm is None:
            return template, "no_api_key"
        if not await self._llm.available() or not self._take_call():
            return template, "user_quota" if quota_blocked() else "budget_exhausted"
        count = min(MAX_BULLETS, len({i.symbol for i in items}) + 1, len(items))
        user = f"Maximum: {count}\n\n<items>\n" + "\n".join(render_items(items)) + "\n</items>"
        try:
            result = await self._llm.parse(
                model=self._settings.llm_model_sentiment,
                system=load_prompt(prompt_version()).text,
                user=user,
                output=SummaryOut,
                max_tokens=1500,
                effort="low",
            )
        except LLMError as exc:
            log.warning("watchlist_summary_llm_failed", reason=exc.reason, error=exc.message)
            if quota_blocked():
                return template, "user_quota"
            return template, "budget_exhausted" if exc.reason == "budget" else "llm_error"
        out = result.value
        if len(out.bullets) > count:
            out = SummaryOut(bullets=out.bullets[:count])
        if found := problems(out, items):
            log.info("watchlist_summary_rejected", problems=found[:5])
            return template, "guard_rejected"
        return to_bullets(out, items), None

    def _take_call(self) -> bool:
        today = self._clock().astimezone(TZ_TR).date()
        if self._count.day != today:
            self._count = _DailyCount(today, 0)
        if self._count.calls >= self._settings.watchlist_summary_llm_max_per_day:
            return False
        self._count.calls += 1
        return True

    def _result(
        self,
        status: Literal["ready", "empty", "no_watchlist"],
        bullets: list[SummaryBullet],
        items: Sequence[Item],
        now: datetime,
        *,
        message: str | None = None,
        note: str | None = None,
        ai: bool = False,
        reason: FallbackReason | None = None,
    ) -> WatchlistDailySummary:
        counts: dict[str, int] = {}
        for i in items:
            counts[i.symbol] = counts.get(i.symbol, 0) + 1
        return WatchlistDailySummary(
            status=status,
            bullets=bullets,
            message=message,
            note=note,
            symbols=sorted(counts, key=lambda s: (-counts[s], s)),
            sources=[
                SummarySource(
                    id=i.id,
                    symbol=i.symbol,
                    kind=i.kind,
                    title=i.title,
                    url=i.url,
                    source_name=i.source_name,
                    published_at=i.published_at,
                )
                for i in items
            ],
            ai_generated=ai,
            fallback_reason=reason if status == "ready" else None,
            window_hours=int(WINDOW.total_seconds() // 3600),
            generated_at=now,
            disclaimer=get_disclaimer(),
        )
