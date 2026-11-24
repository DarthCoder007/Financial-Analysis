"""KAP (Kamuyu Aydınlatma Platformu) disclosure collector and company directory loader.

Endpoints (undocumented, verified 2026-11-22):
  POST https://www.kap.org.tr/tr/api/disclosure/members/byCriteria
       {"fromDate": "YYYY-MM-DD", "toDate": "YYYY-MM-DD",
        "mkkMemberOidList": [...], "subjectList": []}
       -> [{"disclosureIndex", "publishDate": "DD.MM.YYYY HH:MM:SS" (Europe/Istanbul), "kapTitle",
            "disclosureClass": ODA|DKB|FR|DG, "subject", "summary", "stockCodes", "relatedStocks"}]
       Empty member list = whole market. Responses are capped at ~2000 rows; keep windows short.
  GET  https://www.kap.org.tr/tr/api/company/items/IGS/A -> listed companies with OIDs.
  GET  https://www.kap.org.tr/tr/Bildirim/{disclosureIndex} -> public page of one disclosure (HTML,
       0.1 to 3 MB; parsed by app/news/kap_detail.py).
  GET  https://www.kap.org.tr/tr/api/file/download/{32 hex} -> attachment linked on that page. No
       Content-Length; the content is wrapped (app/news/attachments.py, verified 2026-11-24).

KAP rate-limits and sits behind a WAF: calls are serialized and spaced (Pacer).
"""

import asyncio
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import structlog

from app.core.errors import AppError, ProviderUnavailableError
from app.news.attachments import ATTACHMENT_URL
from app.news.directory import BistDirectory
from app.news.normalize import clean_summary, fold
from app.news.types import CollectResult, Importance, RawNewsItem
from app.providers.http import Pacer, request_with_retry

log = structlog.get_logger(__name__)

BASE = "https://www.kap.org.tr/tr/api"
DISCLOSURES_URL = f"{BASE}/disclosure/members/byCriteria"
COMPANIES_URL = f"{BASE}/company/items/IGS/A"
DISCLOSURE_PAGE = "https://www.kap.org.tr/tr/Bildirim/{index}"
REFERER = "https://www.kap.org.tr/tr/bildirim-sorgu"
TZ = ZoneInfo("Europe/Istanbul")

_TICKER = re.compile(r"^[A-Z0-9]{4,6}$")
_HIGH_SUBJECT_KEYWORDS = (
    "ozel durum aciklamasi",
    "yeni is iliskisi",
    "sermaye artirimi",
    "kar payi",
    "birlesme",
    "devralma",
    "bolunme",
    "geri alim programi",
    "ihale",
    "sozlesme",
    "finansal rapor",
    "faaliyet raporu",
    "kredi derecelendirme",
)
BROADCAST_THRESHOLD = 3  # DKB notices listing more tickers than this are market-wide noise


class AttachmentTooLargeError(Exception):
    """The file is larger than the limit; the download was stopped."""


def parse_kap_datetime(raw: str) -> datetime:
    """'21.11.2026 16:45:27' (Europe/Istanbul) -> aware UTC."""
    local = datetime.strptime(raw.strip(), "%d.%m.%Y %H:%M:%S").replace(tzinfo=TZ)
    return local.astimezone(UTC)


def _codes(value: Any) -> list[str]:
    return [c for c in (p.strip().upper() for p in str(value or "").split(",")) if _TICKER.match(c)]


def importance_for(disclosure_class: str, subject: str, n_symbols: int) -> Importance:
    subject_f = fold(subject)
    match disclosure_class:
        case "FR":
            return "high"
        case "ODA":
            return "high" if any(k in subject_f for k in _HIGH_SUBJECT_KEYWORDS) else "medium"
        case "DKB":
            return "medium" if 0 < n_symbols <= BROADCAST_THRESHOLD else "low"
        case _:
            return "low"


def parse_disclosure(
    row: dict[str, Any], *, fetched_at: datetime, known_tickers: frozenset[str] | None = None
) -> RawNewsItem | None:
    index = row.get("disclosureIndex")
    subject = str(row.get("subject") or "").strip()
    publish = row.get("publishDate")
    if not index or not subject or not publish:
        return None
    try:
        published_at = parse_kap_datetime(str(publish))
    except ValueError:
        log.warning("kap_bad_date", index=index, raw=publish)
        return None

    tickers = list(dict.fromkeys(_codes(row.get("stockCodes")) + _codes(row.get("relatedStocks"))))
    if known_tickers:
        tickers = [t for t in tickers if t in known_tickers]
    filer = str(row.get("kapTitle") or "").strip()
    cls = str(row.get("disclosureClass") or "")
    item = RawNewsItem(
        kind="kap_disclosure",
        source="kap",
        source_name="KAP",
        region="TR",
        language="tr",
        title=(f"{filer} — {subject}" if filer else subject)[:500],
        url=DISCLOSURE_PAGE.format(index=index),
        published_at=min(published_at, fetched_at),
        fetched_at=fetched_at,
        summary=clean_summary(row.get("summary"), title=subject),
        category=subject[:200],
        external_id=str(index),
        importance=importance_for(cls, subject, len(tickers)),
    )
    for ticker in tickers:
        item.add_symbol(f"BIST:{ticker}", "source")
    return item


class KapCollector:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        attempts: int = 3,
        backoff_seconds: float = 0.5,
        min_interval_seconds: float = 1.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds
        self._pacer = Pacer(min_interval_seconds)
        self._clock = clock

    async def fetch_directory(self) -> BistDirectory:
        async with self._pacer:
            response = await request_with_retry(
                self._client,
                "GET",
                COMPANIES_URL,
                provider="kap",
                attempts=self._attempts,
                backoff_seconds=self._backoff,
                headers={"Accept": "application/json"},
            )
        rows = _json_list(response)
        directory = BistDirectory.from_kap_rows(rows)
        log.info("kap_directory_loaded", companies=len(directory.companies))
        return directory

    async def fetch_page(self, index: str) -> str | None:
        """HTML of one disclosure, None when KAP does not have it. Raises when KAP is
        unavailable or refuses the request."""
        async with self._pacer:
            response = await request_with_retry(
                self._client,
                "GET",
                DISCLOSURE_PAGE.format(index=index),
                provider="kap",
                attempts=self._attempts,
                backoff_seconds=self._backoff,
            )
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise ProviderUnavailableError(f"KAP returned HTTP {response.status_code}")
        return response.text

    async def fetch_attachment(
        self, url: str, *, max_bytes: int, timeout_seconds: float
    ) -> bytes | None:
        """Content of an attachment, None when KAP does not have it. One attempt: the caller can do
        without the file. Raises AttachmentTooLargeError as soon as the limit is exceeded."""
        if not ATTACHMENT_URL.fullmatch(url):
            raise ValueError("not a KAP attachment")
        content = bytearray()
        try:
            async with (
                self._pacer,
                asyncio.timeout(timeout_seconds),
                self._client.stream("GET", url, follow_redirects=False) as response,
            ):
                if response.status_code == 404:
                    return None
                if response.status_code != 200:
                    raise ProviderUnavailableError(f"KAP returned HTTP {response.status_code}")
                async for chunk in response.aiter_bytes():
                    content += chunk
                    if len(content) > max_bytes:
                        raise AttachmentTooLargeError
        except (httpx.HTTPError, TimeoutError) as exc:
            log.warning("kap_attachment_failed", url=url, error=repr(exc))
            raise ProviderUnavailableError("KAP attachment request failed") from None
        return bytes(content)

    async def collect(
        self,
        *,
        start: date,
        end: date,
        member_oids: list[str] | None = None,
        known_tickers: frozenset[str] | None = None,
        source_key: str = "kap",
    ) -> CollectResult:
        body = {
            "fromDate": start.isoformat(),
            "toDate": end.isoformat(),
            "mkkMemberOidList": member_oids or [],
            "subjectList": [],
        }
        try:
            async with self._pacer:
                response = await request_with_retry(
                    self._client,
                    "POST",
                    DISCLOSURES_URL,
                    provider="kap",
                    attempts=self._attempts,
                    backoff_seconds=self._backoff,
                    json=body,
                    headers={"Accept": "application/json", "Referer": REFERER},
                )
            rows = _json_list(response)
        except AppError as exc:
            log.warning("kap_failed", error=exc.message, body=body)
            return CollectResult(source=source_key, items=[], error=exc.message)

        fetched_at = self._clock()
        items = [
            item
            for row in rows
            if (item := parse_disclosure(row, fetched_at=fetched_at, known_tickers=known_tickers))
        ]
        return CollectResult(source=source_key, items=items)


def _json_list(response: httpx.Response) -> list[dict[str, Any]]:
    if response.status_code != 200:
        raise ProviderUnavailableError(f"KAP returned HTTP {response.status_code}")
    try:
        data = response.json()
    except ValueError:
        raise ProviderUnavailableError("KAP returned a non-JSON response") from None
    if not isinstance(data, list):
        raise ProviderUnavailableError("Unexpected KAP payload")
    return [r for r in data if isinstance(r, dict)]
