"""Body text of KAP disclosures and the catalyst Claude Haiku extracts from it.

Only important disclosures are read, each page once (paced together with the other KAP requests):
first those of assets somebody follows, holds or asks an analysis for, then those of the radar
universe, within an hourly and a daily quota. When the page says little, or its subject usually has
the figures in a file, the first pages of the attached PDF are read too. Whenever the page, the
file, the LLM or a guard fails the disclosure keeps its title and the type its subject implies.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser

import structlog
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import KapDetailRow, NewsItemRow
from app.domain.symbols import Symbol
from app.llm.client import LLMError, StructuredLLM
from app.llm.guards import allowed_numbers, check_text, predictions, sentence_count
from app.llm.templates import load_prompt
from app.news.attachments import attachment_link, pdf_text
from app.news.collectors.kap import AttachmentTooLargeError, KapCollector
from app.news.normalize import fold
from app.news.repository import NewsRepository
from app.schemas.common import Market
from app.schemas.news import CatalystType
from app.sentiment.rules import rule_judgement

log = structlog.get_logger(__name__)

PROMPT_VERSION = "kap.v2"
BATCH_SIZE = 4
MAX_BODY = 6000  # characters
MAX_IMPACT = 240
SHORT_BODY = 400  # characters; such a page usually only refers to its attachment
# Types whose attachments usually hold the figures.
_ATTACHMENT_TYPES: frozenset[CatalystType] = frozenset(
    {"yeni_is_iliskisi", "temettu", "bedelsiz_sermaye", "bilanco", "geri_alim"}
)
_STATEMENT_HEAD = "Finansal rapor, gelir tablosu"

# Automatic or form-like notices whose page adds nothing to the subject.
_NO_CONTENT = (
    "pay bazinda devre kesici",
    "sorumluluk beyani",
    "yatirim kurulusu varant",
    "bistech",
    "viop",
)
# Type implied by the subject (folded), used without an extraction.
_SUBJECT_TYPES: tuple[tuple[str, CatalystType], ...] = (
    ("yeni is iliskisi", "yeni_is_iliskisi"),
    ("ihale", "yeni_is_iliskisi"),
    ("kar payi", "temettu"),
    ("nakit odeme", "temettu"),
    ("sermaye artirim", "bedelsiz_sermaye"),
    ("bedelsiz", "bedelsiz_sermaye"),
    ("finansal rapor", "bilanco"),
    ("faaliyet raporu", "bilanco"),
    ("geri alin", "geri_alim"),
    ("geri alim", "geri_alim"),
    ("pay alim satim", "ortaklik_pay"),
    ("pay edinim", "ortaklik_pay"),
    ("finansal duran varlik", "ortaklik_pay"),
    ("dava", "dava_ceza"),
    ("ceza", "dava_ceza"),
)


def relevant(row: NewsItemRow) -> bool:
    """Important disclosure whose page is worth reading."""
    subject = fold(row.category or "")
    return (
        row.kind == "kap_disclosure"
        and row.importance in ("high", "medium")
        and not any(subject.startswith(s) for s in _NO_CONTENT)
        and rule_judgement(row) is None
    )


def subject_type(subject: str | None) -> CatalystType:
    folded = fold(subject or "")
    return next((kind for key, kind in _SUBJECT_TYPES if key in folded), "diger")


def wants_attachment(row: NewsItemRow, body: str | None) -> bool:
    """Whether the PDF of a disclosure is worth reading. A financial report whose page already has
    the income statement as structured data is not: the PDF repeats it less reliably."""
    if body is None or len(body) < SHORT_BODY:
        return True
    return subject_type(row.category) in _ATTACHMENT_TYPES and not body.startswith(_STATEMENT_HEAD)


# ── page ─────────────────────────────────────────────────
_CONCEPT = "taxonomy-field-name"  # XBRL concept of a row
_SKIPPED_CLASSES = frozenset({"content-en", "taxonomy-field-documentation"})
_SKIPPED_TAGS = frozenset({"script", "style", "noscript"})
_TOOLBAR_END = "YAZDIR"
_BODY_END = "Yukarıdaki açıklamalarımız"
_PLACEHOLDER = re.compile(r"\[[A-Z_]*\]|-")
_BOILERPLATE = frozenset(
    {"Özet Bilgi", "Türkçe", "Turkish", "İngilizce", "English", "Related Companies"}
    | {"İlgili Şirketler", "İlgili Fonlar", "Related Funds", "Bildirim İçeriği", "Açıklamalar"}
)
_PERIOD = re.compile(r"\d{2}\.\d{2}\.\d{4} - \d{2}\.\d{2}\.\d{4}")
_AMOUNT = re.compile(r"-?\d{1,3}(\.\d{3})*(,\d+)?")
# Income statement lines of a financial report: XBRL concept -> heading in the extracted text.
_CONCEPTS = {
    "ifrs-full_Revenue": "Hasılat",
    "kap-fr_InterestIncomeOrExpense": "Net faiz geliri (gideri)",
    "ifrs-full_GrossProfit": "Brüt kâr (zarar)",
    "ifrs-full_ProfitLossFromOperatingActivities": "Esas faaliyet kârı (zararı)",
    "ifrs-full_ProfitLoss": "Net dönem kârı (zararı)",
    "ifrs-full_ProfitLossAttributableToOwnersOfParent": "Ana ortaklığın payı",
}


class _Texts(HTMLParser):
    """(is a concept, text) of every visible Turkish text node."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[tuple[bool, str]] = []
        self._skipped: tuple[str, int] | None = None  # tag, nesting
        self._concept: tuple[str, int] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipped:
            if tag == self._skipped[0]:
                self._skipped = tag, self._skipped[1] + 1
            return
        classes = set((dict(attrs).get("class") or "").split())
        if tag in _SKIPPED_TAGS or classes & _SKIPPED_CLASSES:
            self._skipped = tag, 1
        elif self._concept and tag == self._concept[0]:
            self._concept = tag, self._concept[1] + 1
        elif _CONCEPT in classes:
            self._concept = tag, 1

    def handle_endtag(self, tag: str) -> None:
        if self._skipped:
            if tag == self._skipped[0]:
                depth = self._skipped[1] - 1
                self._skipped = (tag, depth) if depth else None
        elif self._concept and tag == self._concept[0]:
            depth = self._concept[1] - 1
            self._concept = (tag, depth) if depth else None

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text and self._skipped is None:
            self.chunks.append((self._concept is not None, text))


def parse_body(html: str) -> str | None:
    """Text of the disclosure, None when the page does not have the known layout."""
    parser = _Texts()
    parser.feed(html)
    parser.close()
    texts = [text for _, text in parser.chunks]
    if _TOOLBAR_END not in texts:
        return None
    start = len(texts) - texts[::-1].index(_TOOLBAR_END)
    chunks = parser.chunks[start:]
    statement = _income_statement(chunks)
    lines = statement or _plain_lines(chunks)
    body = "\n".join(lines)
    if len(body) > MAX_BODY:
        body = body[:MAX_BODY].rsplit("\n", 1)[0]
    return body.strip() or None


def _plain_lines(chunks: Sequence[tuple[bool, str]]) -> list[str]:
    lines: list[str] = []
    for concept, text in chunks:
        if text.startswith(_BODY_END):
            break
        if concept or text in _BOILERPLATE or _PLACEHOLDER.fullmatch(text):
            continue
        lines.append(text)
    return lines


def _income_statement(chunks: Sequence[tuple[bool, str]]) -> list[str]:
    """The main lines of a financial report's income statement; the report itself has thousands of
    cells. Empty for other disclosures."""
    unit = ""
    periods: list[str] = []
    found: dict[str, str] = {}
    for i, (concept, text) in enumerate(chunks):
        if not concept:
            if text == "Sunum Para Birimi" and i + 1 < len(chunks):
                unit, periods = chunks[i + 1][1], []
            elif _PERIOD.fullmatch(text) and text not in periods:
                periods.append(text)
            continue
        name = _CONCEPTS.get(text.split("|")[0])
        if name is None or name in found or not periods:
            continue
        values: list[str] = []
        for is_concept, cell in chunks[i + 1 :]:
            if is_concept or (values and not _AMOUNT.fullmatch(cell)):
                break
            if _AMOUNT.fullmatch(cell):
                values.append(cell)
        if len(values) >= len(periods):  # a footnote column can come first
            cells = zip(periods, values[-len(periods) :], strict=True)
            found[name] = f"{name}: " + "; ".join(f"{p}: {v}" for p, v in cells)
    if not found:
        return []
    head = [_STATEMENT_HEAD, f"Sunum para birimi (tutarların birimi): {unit}"]
    return head + list(found.values())


# ── extraction ───────────────────────────────────────────
class CatalystJudgement(BaseModel):
    id: str
    catalyst_type: CatalystType
    impact_summary: str | None


class CatalystsOut(BaseModel):
    results: list[CatalystJudgement]


def impact_problems(text: str, source: str) -> list[str]:
    found = check_text(text, allowed_numbers([source]))
    found += [f"öngörü ifadesi: '{p}'" for p in predictions(text)]
    if not text or len(text) > MAX_IMPACT:
        found.append("uzunluk")
    if sentence_count(text) != 1:
        found.append("tek cümle değil")
    return found


def _escape(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›").replace('"', "'")


@dataclass(frozen=True, slots=True)
class DisclosureText:
    body: str | None
    attachment: str | None = None  # first pages of the PDF


def render(row: NewsItemRow, text: DisclosureText) -> str:
    attachment = ""
    if text.attachment:
        attachment = f"<attachment>\n{_escape(text.attachment)}\n</attachment>\n"
    return (
        f'<disclosure id="{row.id}">\n'
        f"title: {_escape(row.title)}\n"
        f"summary: {_escape(row.summary or '-')}\n"
        f"<body>\n{_escape(text.body or '-')}\n</body>\n"
        f"{attachment}"
        "</disclosure>"
    )


@dataclass(frozen=True, slots=True)
class KapCatalyst:
    catalyst_type: CatalystType
    impact_summary: str | None  # None: only the title is known


def catalyst_of(row: NewsItemRow, detail: KapDetailRow | None) -> KapCatalyst:
    if detail is None or detail.catalyst_type is None:
        return KapCatalyst(subject_type(row.category), None)
    return KapCatalyst(detail.catalyst_type, detail.impact_summary)  # type: ignore[arg-type]


Symbols = Callable[[], Awaitable[list[Symbol]]]


class KapDetailService:
    def __init__(
        self,
        repo: NewsRepository,
        kap: KapCollector,
        llm: StructuredLLM | None,
        settings: Settings,
        *,
        followed: Symbols,
        universe: Symbols,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._kap = kap
        # Without an LLM the text would not be used: the pages are not requested at all.
        self._llm = llm if settings.kap_detail_enabled else None
        self._settings = settings
        self._followed = followed
        self._universe = universe
        self._clock = clock
        self._prompt = load_prompt(PROMPT_VERSION)
        self._lock = asyncio.Lock()  # no page or extraction twice

    async def run(self) -> int:
        """Scheduler job: disclosures of every followed or held BIST stock, then the most important
        ones of the radar universe."""
        since = self._clock() - timedelta(days=self._settings.kap_detail_lookback_days)
        limit = await self._page_allowance()
        followed = _bist(await self._followed())
        done, tried = await self._process(followed, since, limit)
        if self._settings.kap_detail_radar_universe and tried < limit:
            known = set(followed)
            others = [s for s in _bist(await self._universe()) if s not in known]
            more, _ = await self._process(others, since, limit - tried, material=True)
            done += more
        if done:
            log.info("kap_details_extracted", count=done)
        return done

    async def _page_allowance(self) -> int:
        """Pages this run may request."""
        s, now = self._settings, self._clock()
        hour, _ = await self._repo.detail_requests(now - timedelta(hours=1))
        day, _ = await self._repo.detail_requests(now - timedelta(days=1))
        left = min(s.kap_detail_max_per_hour - hour, s.kap_detail_max_per_day - day)
        return max(0, min(s.kap_detail_max_per_run, left))

    async def ensure(self, symbol: Symbol, *, since: datetime) -> int:
        """Before an analysis: the newest disclosures of one stock."""
        if symbol.market is not Market.BIST:
            return 0
        limit = self._settings.kap_detail_on_demand
        done, _ = await self._process([symbol.canonical], since, limit)
        return done

    async def extracted(self, rows: Collection[NewsItemRow]) -> dict[str, KapCatalyst]:
        """Catalysts whose text has been read (by news id)."""
        ids = {r.id: r for r in rows if r.kind == "kap_disclosure"}
        details = await self._repo.details(ids) if ids else {}
        return {k: catalyst_of(ids[k], d) for k, d in details.items()}

    async def catalysts(self, rows: Collection[NewsItemRow]) -> dict[str, KapCatalyst]:
        """Catalyst of every relevant disclosure among the rows (by news id)."""
        wanted = [r for r in rows if relevant(r)]
        details = await self._repo.details([r.id for r in wanted]) if wanted else {}
        return {r.id: catalyst_of(r, details.get(r.id)) for r in wanted}

    async def latest_impacts(
        self, symbols: Collection[str], *, max_mentions: int
    ) -> dict[str, tuple[NewsItemRow, KapDetailRow]]:
        """Newest disclosure with an impact sentence by symbol."""
        if not symbols:
            return {}
        since = self._clock() - timedelta(days=self._settings.kap_detail_lookback_days)
        return await self._repo.latest_impacts(symbols, since=since, max_mentions=max_mentions)

    async def _process(
        self,
        symbols: list[str],
        since: datetime,
        limit: int,
        *,
        material: bool = False,
    ) -> tuple[int, int]:
        """(catalysts extracted, disclosures tried: the limit when KAP or the LLM cannot be used)"""
        if self._llm is None or not symbols or limit <= 0:
            return 0, 0
        if not await self._llm.available():  # the pages can wait as well
            return 0, limit
        done = tried = 0
        stopped = False
        async with self._lock:
            pending = await self._repo.pending_details(
                symbols,
                since=since,
                max_attempts=self._settings.kap_detail_max_attempts,
                limit=limit * 5,  # notices without content are filtered below
                material=material,
            )
            wanted = [p for p in pending if relevant(p[0])][:limit]
            for i in range(0, len(wanted), BATCH_SIZE):
                batch = []
                for row, detail in wanted[i : i + BATCH_SIZE]:
                    tried += 1
                    try:
                        text = _known(detail) or await self._fetch(row)
                    except AppError as exc:  # KAP is down or asks for a pause: the next run retries
                        log.warning("kap_page_failed", news_id=row.id, error=exc.message)
                        await self._repo.detail_failed(row.id, exc.message)
                        stopped = True
                        break
                    if text:
                        batch.append((row, text))
                if batch:
                    try:
                        done += await self._extract(self._llm, batch)
                    except LLMError as exc:
                        log.warning("kap_extract_failed", error=exc.message, reason=exc.reason)
                        if exc.outage:
                            stopped = True  # nothing wrong with the disclosures: not an attempt
                        else:
                            for row, _ in batch:
                                await self._repo.detail_failed(row.id, exc.message)
                if stopped:
                    break
        return done, limit if stopped else tried

    async def _fetch(self, row: NewsItemRow) -> DisclosureText | None:
        html = await self._kap.fetch_page(row.external_id or "")
        body = await asyncio.to_thread(parse_body, html) if html else None
        values: dict[str, object] = {"body": body, "fetched_at": self._clock(), "error": None}
        attachment = None
        if html and wants_attachment(row, body) and (url := attachment_link(html)):
            status, attachment = await self._attachment(url)
            values["attachment_url"] = url
            values["attachment_status"] = status
            values["attachment_text"] = attachment
            if status != "quota":
                values["attachment_at"] = self._clock()
        await self._repo.save_detail(row.id, **values)
        if body is None and attachment is None:
            await self._repo.detail_failed(row.id, "page not found" if html is None else "no body")
            return None
        return DisclosureText(body, attachment)

    async def _attachment(self, url: str) -> tuple[str, str | None]:
        """(status, text). A file that cannot be had or read leaves the text of the page."""
        s, now = self._settings, self._clock()
        if not s.kap_attachment_enabled:
            return "quota", None
        _, hour = await self._repo.detail_requests(now - timedelta(hours=1))
        _, day = await self._repo.detail_requests(now - timedelta(days=1))
        if hour >= s.kap_attachment_max_per_hour or day >= s.kap_attachment_max_per_day:
            return "quota", None
        try:
            content = await self._kap.fetch_attachment(
                url,
                max_bytes=s.kap_attachment_max_bytes,
                timeout_seconds=s.kap_attachment_timeout_seconds,
            )
        except AttachmentTooLargeError:
            return "too_large", None
        except AppError:
            return "failed", None
        if content is None:
            return "failed", None
        try:
            text = await asyncio.wait_for(
                asyncio.to_thread(pdf_text, content, max_pages=s.kap_attachment_max_pages),
                timeout=s.kap_attachment_timeout_seconds,
            )
        except TimeoutError:
            log.warning("kap_attachment_slow", url=url, size=len(content))
            return "failed", None
        return ("read", text) if text else ("no_text", None)

    async def _extract(
        self, llm: StructuredLLM, batch: Sequence[tuple[NewsItemRow, DisclosureText]]
    ) -> int:
        sources = {row.id: render(row, text) for row, text in batch}
        result = await llm.parse(
            model=self._settings.llm_model_sentiment,
            system=self._prompt.text,
            user=f"Extract the catalysts of these {len(batch)} disclosures. Return one result per "
            "id.\n\n" + "\n\n".join(sources.values()),
            output=CatalystsOut,
            max_tokens=4000,
            effort="low",
        )
        now = self._clock()
        done: set[str] = set()
        for j in result.value.results:
            if j.id not in sources or j.id in done:
                continue  # unknown or duplicate id
            text = " ".join((j.impact_summary or "").split())
            if text and (found := impact_problems(text, sources[j.id])):
                log.info("kap_impact_rejected", news_id=j.id, problems=found[:5])
                text = ""
            await self._repo.save_detail(
                j.id,
                catalyst_type=j.catalyst_type,
                impact_summary=text or None,
                model=result.model,
                prompt_version=self._prompt.version,
                extracted_at=now,
                error=None,
            )
            done.add(j.id)
        for news_id in sources.keys() - done:
            await self._repo.detail_failed(news_id, "missing from LLM output")
        return len(done)


def _bist(symbols: Sequence[Symbol]) -> list[str]:
    return list(dict.fromkeys(s.canonical for s in symbols if s.market is Market.BIST))


def _known(detail: KapDetailRow | None) -> DisclosureText | None:
    """Text stored by an earlier run whose extraction failed."""
    if detail is None or not (detail.body or detail.attachment_text):
        return None
    return DisclosureText(detail.body, detail.attachment_text)
