"""Macro agenda of the day: index moves and the exchange rate (code), decisions in the trusted feeds
(stored news) and two bullets about them (Haiku, guarded; template otherwise).

One row per day. It is rewritten only when its inputs change, so the LLM is called a few times a
day at most. Nothing in here raises: without data reports simply have no macro context.
"""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.errors import AppError
from app.core.language import turkish
from app.db.models import MacroDigestRow
from app.digest.facts import TZ_TR
from app.llm.client import LLMError, StructuredLLM
from app.macro.repository import MacroRepository
from app.macro.rules import (
    TRUSTED_SOURCES,
    MacroFact,
    MacroHeadline,
    Section,
    category_of,
    fingerprint,
    fx_fact,
    index_fact,
    pick_headlines,
    template_bullet,
)
from app.macro.text import PROMPT_VERSION, write_bullets
from app.news.repository import NewsRepository
from app.providers.tcmb import TcmbClient
from app.regime.service import RegimeService
from app.schemas.common import Market
from app.schemas.macro import MacroBullet, MacroHeadlineInfo, MacroInfo

log = structlog.get_logger(__name__)

HEADLINE_WINDOW = timedelta(hours=72)  # a Thursday decision is still the agenda on Saturday
MAX_AGE = timedelta(hours=36)  # older rows are not shown
REFRESH_AFTER = timedelta(hours=6)  # for an analysis while the scheduler is off
BUDGET_SECONDS = 20.0
FX_BUDGET_SECONDS = 12.0  # the first connection to TCMB took 9 s (2026-11-25)
FX_PREVIOUS_BUDGET_SECONDS = 4.0
_SECTIONS: tuple[Section, ...] = ("tr", "us")


class MacroService:
    def __init__(
        self,
        store: MacroRepository,
        *,
        news_repo: NewsRepository,
        regimes: RegimeService,
        tcmb: TcmbClient,
        llm: StructuredLLM | None,
        settings: Settings,
        clock: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._news = news_repo
        self._regimes = regimes
        self._tcmb = tcmb
        self._llm = llm if settings.macro_llm_enabled else None
        self._settings = settings
        self._clock = clock
        self._lock = asyncio.Lock()

    # ── reads ────────────────────────────────────────────
    async def context(self, market: Market) -> MacroInfo | None:
        """What concerns a market: American stocks get the American part only."""
        if not self._settings.macro_enabled:
            return None
        try:
            row = await self._store.latest()
            now = self._clock()
            if row is None or now - row.updated_at > REFRESH_AFTER:
                try:
                    async with asyncio.timeout(BUDGET_SECONDS):
                        await self.refresh()
                except TimeoutError:
                    log.info("macro_refresh_timeout")
                row = await self._store.latest()
        except SQLAlchemyError:
            log.exception("macro_load_failed")
            return None
        except Exception:  # an extra must not cost the report
            log.exception("macro_failed")
            return None
        if row is None or now - row.updated_at > MAX_AGE:
            return None
        sections = ("us",) if market in (Market.NASDAQ, Market.NYSE) else _SECTIONS
        return _info(row, sections)

    # ── job ──────────────────────────────────────────────
    @turkish
    async def refresh(self) -> bool:
        """Whether new text was written."""
        if not self._settings.macro_enabled:
            return False
        async with self._lock:
            now = self._clock()
            facts = await self._facts()
            headlines = await self._headlines(now)
            if not facts:
                return False  # every price source is down: keep what is there
            key = fingerprint(facts, headlines)
            day = now.astimezone(TZ_TR).date()
            row = await self._store.get(day)
            calls = row.llm_calls if row else 0
            may_write = (
                self._llm is not None
                and calls < self._settings.macro_llm_max_per_day
                and await self._llm.available()
            )
            same = row is not None and row.fingerprint == key
            if row is not None and same and (row.llm_model is not None or not may_write):
                await self._store.touch(day, now)
                return False
            bullets: dict[Section, str] = {}
            model = None
            if self._llm is not None and may_write:
                calls += 1
                try:
                    bullets, model = await write_bullets(
                        self._llm, self._settings, facts, headlines
                    )
                except LLMError as exc:
                    if exc.reason == "budget":
                        calls -= 1  # no call was made
                    log.warning("macro_text_failed", error=exc.message, reason=exc.reason)
            shown = []
            for section in _SECTIONS:
                text = bullets.get(section) or template_bullet(section, facts, headlines)
                if text:
                    shown.append({"section": section, "text": text})
            await self._store.save(
                MacroDigestRow(
                    date=day,
                    facts=[asdict(f) for f in facts],
                    headlines=[_stored(h) for h in headlines],
                    bullets=shown,
                    fingerprint=key,
                    llm_calls=calls,
                    llm_model=model if bullets else None,
                    prompt_version=PROMPT_VERSION if bullets else None,
                    updated_at=now,
                )
            )
            days = self._settings.macro_retention_days
            await self._store.prune(day - timedelta(days=days))
        log.info("macro_written", llm=model is not None, headlines=len(headlines))
        return True

    # ── inputs ───────────────────────────────────────────
    async def _facts(self) -> list[MacroFact]:
        bist, spy, fx = await asyncio.gather(
            self._regimes.get(Market.BIST), self._regimes.get(Market.NYSE), self._fx()
        )
        found: list[MacroFact | None] = [
            index_fact("tr", "bist100", bist.name, bist.closes) if bist else None,
            fx,
            index_fact("us", "sp500", f"{spy.name} (SPY)", spy.closes) if spy else None,
        ]
        return [f for f in found if f is not None]

    async def _fx(self) -> MacroFact | None:
        try:
            async with asyncio.timeout(FX_BUDGET_SECONDS):
                quote = await self._tcmb.usd_try()
            try:
                async with asyncio.timeout(FX_PREVIOUS_BUDGET_SECONDS):
                    before = await self._tcmb.usd_try_on(quote.date - timedelta(days=1))
            except (AppError, TimeoutError):
                return fx_fact(quote.rate, quote.date, None)
            return fx_fact(quote.rate, quote.date, before.rate)
        except (AppError, TimeoutError) as exc:
            log.info("macro_fx_unavailable", error=repr(exc))
            return None
        except Exception:
            log.exception("macro_fx_failed")
            return None

    async def _headlines(self, now: datetime) -> list[MacroHeadline]:
        rows = await self._news.general_items(
            TRUSTED_SOURCES, since=now - HEADLINE_WINDOW, until=now
        )
        found = []
        for r in rows:
            category = category_of(r.title)
            if category is not None:
                found.append(
                    MacroHeadline(r.id, category, r.title, r.source_name, r.url, r.published_at)
                )
        return pick_headlines(found)


def _stored(h: MacroHeadline) -> dict[str, Any]:
    return {**asdict(h), "published_at": h.published_at.isoformat(), "section": h.section}


def _index_session(row: MacroDigestRow, key: str) -> date | None:
    """None for rows written before facts carried their session."""
    for f in row.facts:
        if f["key"] == key and (session := f.get("session")):
            return date.fromisoformat(session)
    return None


def _info(row: MacroDigestRow, sections: Sequence[str]) -> MacroInfo | None:
    bullets = [
        MacroBullet(section=b["section"], text=b["text"])
        for b in row.bullets
        if b["section"] in sections
    ]
    facts = [f["text"] for f in row.facts if f["section"] in sections]
    if not (bullets or facts):
        return None
    return MacroInfo(
        as_of=row.updated_at,
        bullets=bullets,
        facts=facts,
        headlines=[
            MacroHeadlineInfo.model_validate(
                {k: h[k] for k in ("id", "category", "title", "source_name", "url", "published_at")}
            )
            for h in row.headlines
            if h["section"] in sections
        ],
        index_session=_index_session(row, "bist100" if "tr" in sections else "sp500"),
        mode="llm" if row.llm_model else "template",
    )
