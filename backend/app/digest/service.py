"""Scheduler job: one short summary of the night per device, on working days from 09:30 (Istanbul).

The job runs every ten minutes in the morning and skips devices that already have today's digest, so
a server started late, a sleeping computer or a price outage only delays it.
"""

import asyncio
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

import structlog

from app.core.config import Settings
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, RateLimitedError
from app.core.language import turkish
from app.db.models import MorningDigestRow
from app.digest.facts import (
    BENCHMARKS,
    Disclosure,
    Facts,
    Night,
    code,
    may_wait,
    night_for,
    pick_disclosures,
    session_close,
    template_bullets,
)
from app.digest.repository import DigestRepository
from app.digest.text import PROMPT_VERSION, write_bullets
from app.domain.periods import fetch_start
from app.domain.symbols import Symbol, parse_symbol
from app.llm.client import LLMError, StructuredLLM
from app.news.collectors.kap import BROADCAST_THRESHOLD
from app.news.repository import NewsRepository
from app.schemas.common import Interval, Market, Range
from app.schemas.digest import DigestClose, DigestDisclosure, DigestPage, MorningDigest
from app.services.price_service import PriceService, price_decimals

log = structlog.get_logger(__name__)

LOAD_CONCURRENCY = 4
LOAD_BUDGET_SECONDS = 90.0
MAX_DISCLOSURES = 6
NOTIFY_WINDOW = timedelta(hours=8)  # a phone that was off does not get it in the evening
READ_WINDOW = timedelta(days=7)
RETENTION = timedelta(days=30)
_US = (Market.NASDAQ, Market.NYSE)


class DigestService:
    def __init__(
        self,
        repo: DigestRepository,
        *,
        prices: PriceService,
        news_repo: NewsRepository,
        llm: StructuredLLM | None,
        settings: Settings,
        name_for: Callable[[str], str | None],
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._prices = prices
        self._news = news_repo
        self._llm = llm if settings.digest_llm_enabled else None
        self._settings = settings
        self._name_for = name_for
        self._clock = clock

    # ── reads ───────────────────────────────────────────
    async def page(self, device_id: str) -> DigestPage:
        row = await self._repo.latest(device_id, since=self._clock() - READ_WINDOW)
        return DigestPage(
            digest=to_schema(row) if row else None,
            disclaimer=get_disclaimer(),
        )

    async def fresh(self, device_id: str) -> MorningDigest | None:
        """Worth a notification."""
        row = await self._repo.latest(device_id, since=self._clock() - NOTIFY_WINDOW)
        return to_schema(row) if row else None

    # ── job ─────────────────────────────────────────────
    @turkish
    async def run(self) -> int:
        """Returns how many digests were written."""
        night = night_for(self._clock())
        if night is None:
            return 0
        done = await self._repo.devices_done(night.day)
        groups: dict[frozenset[str], list[str]] = {}
        for device, symbols in (await self._repo.assets_by_device()).items():
            if device not in done:
                groups.setdefault(symbols, []).append(device)
        if not groups:
            return 0
        wanted = {s for symbols in groups for s in symbols} | set(BENCHMARKS)
        closes, failed = await self._closes(wanted, night)
        written = 0
        usable = self._llm is not None and await self._llm.available()
        llm_calls = self._settings.digest_llm_max_per_run if usable else 0
        for symbols, devices in sorted(groups.items(), key=lambda g: -len(g[1])):
            if failed & {*symbols, *BENCHMARKS} and may_wait(self._clock()):
                continue  # the next run tries again
            facts = await self._facts(symbols, closes, night)
            if facts.empty:
                continue
            bullets, model = template_bullets(facts), None
            if self._llm and llm_calls:
                llm_calls -= 1
                try:
                    if result := await write_bullets(self._llm, self._settings, facts):
                        bullets, model = result
                except LLMError as exc:
                    log.warning("digest_llm_failed", reason=exc.reason, error=exc.message)
                    if exc.outage:
                        llm_calls = 0
            await self._repo.save([self._row(d, night, facts, bullets, model) for d in devices])
            written += len(devices)
        log.info("digest_run", groups=len(groups), written=written, unpriced=sorted(failed))
        return written

    async def prune(self) -> None:
        await self._repo.prune(self._clock() - RETENTION)

    def _row(
        self, device: str, night: Night, facts: Facts, bullets: list[str], model: str | None
    ) -> MorningDigestRow:
        return MorningDigestRow(
            device_id=device,
            date=night.day,
            bullets=bullets,
            closes=[c.model_dump(mode="json") for c in facts.closes],
            disclosures=[d.item.model_dump(mode="json") for d in facts.disclosures],
            llm_model=model,
            prompt_version=PROMPT_VERSION if model else None,
            created_at=self._clock(),
        )

    async def _facts(
        self, symbols: frozenset[str], closes: dict[str, DigestClose], night: Night
    ) -> Facts:
        followed = [closes[s].model_copy(update={"followed": True}) for s in symbols if s in closes]
        followed.sort(key=lambda c: (-abs(c.change_1d), c.symbol))
        general = [closes[s] for s in BENCHMARKS if s in closes and s not in symbols]
        bist = sorted(s for s in symbols if parse_symbol(s).market is Market.BIST)
        return Facts(
            closes=[*general, *followed],
            disclosures=await self._disclosures(bist, night),
            follows_bist=bool(bist),
        )

    async def _disclosures(self, symbols: list[str], night: Night) -> list[Disclosure]:
        if not symbols:
            return []
        rows = await self._news.new_disclosures(symbols, since=night.since, until=night.until)
        mentions = await self._news.mention_counts([r.id for _, r in rows])
        found = [
            (
                Disclosure(
                    item=DigestDisclosure(
                        symbol=symbol, title=r.title, url=r.url, published_at=r.published_at
                    ),
                    label=r.sentiment_label or "unscored",
                    summary=r.summary,
                ),
                bool(r.sentiment_material),
                abs(r.sentiment_score or 0.0) if r.sentiment_material else 0.0,
            )
            for symbol, r in rows
            if mentions[r.id] <= BROADCAST_THRESHOLD
        ]
        return pick_disclosures(found, MAX_DISCLOSURES)

    async def _closes(
        self, wanted: Iterable[str], night: Night
    ) -> tuple[dict[str, DigestClose], set[str]]:
        """Closes of the US session (none on a holiday) and the symbols that could not be loaded."""
        symbols = [s for s in map(parse_symbol, sorted(wanted)) if s.market in _US]
        sem = asyncio.Semaphore(LOAD_CONCURRENCY)
        deadline = asyncio.get_running_loop().time() + LOAD_BUDGET_SECONDS
        failed: set[str] = set()
        throttled = False

        async def load(symbol: Symbol) -> DigestClose | None:
            nonlocal throttled
            try:
                async with asyncio.timeout_at(deadline), sem:
                    if not throttled:
                        return await self._close(symbol, night)
            except RateLimitedError:
                throttled = True
            except (AppError, TimeoutError) as exc:
                log.info("digest_price_failed", symbol=symbol.canonical, error=type(exc).__name__)
            except Exception:  # one broken series must not end the run
                log.exception("digest_close_failed", symbol=symbol.canonical)
            failed.add(symbol.canonical)
            return None

        loaded = await asyncio.gather(*(load(s) for s in symbols))
        return {c.symbol: c for c in loaded if c}, failed

    async def _close(self, symbol: Symbol, night: Night) -> DigestClose | None:
        today = self._prices.today()
        frame, _ = await self._prices.get_frame(
            symbol, Interval.D1, fetch_start(today, Interval.D1, Range.M1, 0), today, bulk=True
        )
        found = session_close(frame.bars, night.us_session)
        if found is None:
            return None
        raw = symbol.canonical
        name = BENCHMARKS.get(raw) or self._name_for(raw) or frame.name or code(raw)
        return DigestClose(
            symbol=raw,
            name=name,
            close=round(found[0], price_decimals(frame)),
            change_1d=round(found[1], 6),
            session=night.us_session,
            followed=False,
        )


def to_schema(row: MorningDigestRow) -> MorningDigest:
    return MorningDigest(
        id=f"digest-{row.date.isoformat()}",
        date=row.date,
        bullets=row.bullets,
        closes=[DigestClose.model_validate(c) for c in row.closes],
        disclosures=[DigestDisclosure.model_validate(d) for d in row.disclosures],
        ai_generated=row.llm_model is not None,
        generated_at=row.created_at,
    )
