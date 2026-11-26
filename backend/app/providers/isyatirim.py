"""Ratios of BIST companies from İş Yatırım's public overview page, no key needed.

    GET https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/Temel-Degerler-Ve-Oranlar.aspx
    (verified 2026-11-23: ~630 companies on one page, 1.7 MB; robots.txt allows it, unlike the
    JSON services below /_layouts/, which are therefore not used)

Two tables, found by `data-csvname`; columns are found by their headings, so a changed layout is
reported as unavailable instead of being read wrongly. Numbers are Turkish ("454.020,0"). "A/D"
means "not meaningful": below 0 or above 40. All values refer to the previous close.
"""

import asyncio
import re
from dataclasses import dataclass
from html.parser import HTMLParser

import httpx
import structlog

from app.core.errors import ProviderUnavailableError
from app.providers.http import fetch_document

log = structlog.get_logger(__name__)

PAGE_URL = "https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/Temel-Degerler-Ve-Oranlar.aspx"
MIN_COMPANIES = 100  # fewer rows: the page is incomplete
_NOT_MEANINGFUL = "A/D"
_NUMBER = re.compile(r"\d{1,3}(\.\d{3})*(,\d+)?|\d+(,\d+)?")


@dataclass(frozen=True, slots=True)
class CompanyRatios:
    close: float | None
    market_cap: float | None  # TRY
    pe: float | None
    pb: float | None
    not_meaningful: frozenset[str]  # "pe", "pb": published as A/D
    period: str | None  # last reported quarter, "2026-09"
    sector: str | None = None  # as published ("Bankacılık"); Yahoo has none for BIST


class _Rows(HTMLParser):
    """Cell texts of every table row."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.rows[-1].append("")
            self._in_cell = True
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th", "tr"):
            self._in_cell = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self.rows[-1][-1] += data


def _table(html: str, name: str) -> dict[str, dict[str, str]]:
    """Rows by stock code: {heading: text}."""
    found = re.search(rf'<table[^>]*data-csvname="{name}"[^>]*>(.*?)</table>', html, re.DOTALL)
    if found is None:
        raise ValueError(f"table {name} not found")
    parser = _Rows()
    parser.feed(found.group(1))
    rows = [[" ".join(cell.split()) for cell in row] for row in parser.rows]
    if not rows or "Kod" not in rows[0]:
        raise ValueError(f"table {name} has no headings")
    head = rows[0]
    code = head.index("Kod")
    return {
        row[code]: dict(zip(head, row, strict=True)) for row in rows[1:] if len(row) == len(head)
    }


def _positive(text: str) -> float | None:
    if not _NUMBER.fullmatch(text):
        return None
    value = float(text.replace(".", "").replace(",", "."))
    return value if value > 0 else None


def _period(text: str) -> str | None:
    found = re.fullmatch(r"(\d{1,2})/(20\d{2})", text)
    if found is None or not 1 <= int(found.group(1)) <= 12:
        return None
    return f"{found.group(2)}-{int(found.group(1)):02d}"


def parse_page(html: str, *, min_companies: int = MIN_COMPANIES) -> dict[str, CompanyRatios]:
    """Raises ValueError when the page does not look as expected."""
    summary, ratios = _table(html, "temelozet"), _table(html, "temelfinansal")
    if min(len(summary), len(ratios)) < min_companies:
        raise ValueError(f"only {len(summary)}/{len(ratios)} companies")
    companies = {}
    try:
        for code, row in ratios.items():
            overview = summary.get(code)
            cap = _positive(overview["Piyasa Değeri (mn TL)"]) if overview else None
            raw = {"pe": row["F/K"], "pb": row["PD/DD"]}
            companies[code] = CompanyRatios(
                close=_positive(row["Kapanış (TL)"]),
                market_cap=None if cap is None else round(cap * 1_000_000, 2),
                pe=_positive(raw["pe"]),
                pb=_positive(raw["pb"]),
                not_meaningful=frozenset(k for k, v in raw.items() if v == _NOT_MEANINGFUL),
                period=_period(row["Son Dönem"]),
                sector=((overview.get("Sektör") or "").strip() or None) if overview else None,
            )
    except KeyError as exc:
        raise ValueError(f"column {exc} not found") from None
    return companies


class IsYatirimClient:
    def __init__(
        self, client: httpx.AsyncClient, *, attempts: int = 3, backoff_seconds: float = 0.5
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds

    async def companies(self) -> dict[str, CompanyRatios]:
        response = await fetch_document(
            self._client,
            PAGE_URL,
            provider="isyatirim",
            attempts=self._attempts,
            backoff_seconds=self._backoff,
        )
        try:  # 1.7 MB of HTML: not on the event loop
            return await asyncio.to_thread(parse_page, response.text)
        except ValueError as exc:
            log.warning("isyatirim_unreadable", error=str(exc))
            raise ProviderUnavailableError(
                "isyatirim page has an unexpected layout", details={"provider": "isyatirim"}
            ) from None
