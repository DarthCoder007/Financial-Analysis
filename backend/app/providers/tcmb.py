"""USD/TRY from the central bank (TCMB), no key needed.

    GET https://www.tcmb.gov.tr/kurlar/today.xml  (verified 2026-11-23)
    <Tarih_Date Tarih="20.11.2026" ...><Currency Kod="USD"><Unit>1</Unit>
        <ForexBuying>50.4028</ForexBuying><ForexSelling>50.4936</ForexSelling>...

A past day: GET https://www.tcmb.gov.tr/kurlar/202611/20112026.xml, same format; 404 on weekends and
holidays.

Indicative rates, one per working day around 15:30; weekends and holidays repeat the last one.
The buying rate is used in both directions (the usual choice for valuing foreign assets), so the
TRY and USD balances always describe the same amount.
"""

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import httpx
import structlog

from app.core.errors import ProviderUnavailableError
from app.providers.http import fetch_document, request_with_retry

log = structlog.get_logger(__name__)

RATES_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
ARCHIVE_URL = "https://www.tcmb.gov.tr/kurlar/{day:%Y%m/%d%m%Y}.xml"
MAX_LOOKBACK_DAYS = 10  # longest holiday
_PLAUSIBLE = (1.0, 10_000.0)


@dataclass(frozen=True, slots=True)
class FxQuote:
    rate: float  # TRY for one USD
    date: date


def parse_usd_try(content: bytes) -> FxQuote:
    """Raises ValueError when the document does not hold a plausible rate."""
    text = content.decode("utf-8-sig")  # the parser ignores the declared encoding of a str
    if "<!DOCTYPE" in text:
        raise ValueError("unexpected document type")
    try:
        root = ET.fromstring(text)  # noqa: S314 - no document type, hence no entities
    except ET.ParseError as exc:
        raise ValueError(f"invalid XML: {exc}") from None
    node = root.find("Currency[@Kod='USD']")
    if node is None:
        raise ValueError("no USD entry")
    unit = float(node.findtext("Unit") or "nan")
    rate = float(node.findtext("ForexBuying") or "nan") / unit if unit else math.nan
    if not (math.isfinite(rate) and _PLAUSIBLE[0] < rate < _PLAUSIBLE[1]):
        raise ValueError(f"implausible rate {rate}")
    day = datetime.strptime(root.get("Tarih", ""), "%d.%m.%Y").date()  # noqa: DTZ007
    return FxQuote(rate=rate, date=day)


class TcmbClient:
    def __init__(
        self, client: httpx.AsyncClient, *, attempts: int = 3, backoff_seconds: float = 0.5
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds

    async def usd_try(self) -> FxQuote:
        response = await fetch_document(
            self._client,
            RATES_URL,
            provider="tcmb",
            attempts=self._attempts,
            backoff_seconds=self._backoff,
        )
        return _parse(response.content)

    async def usd_try_on(self, day: date) -> FxQuote:
        """Rate of a past day, or of the last working day before it."""
        for back in range(MAX_LOOKBACK_DAYS + 1):
            at = day - timedelta(days=back)
            if at.weekday() >= 5:
                continue
            try:
                response = await request_with_retry(
                    self._client,
                    "GET",
                    ARCHIVE_URL.format(day=at),
                    provider="tcmb",
                    attempts=self._attempts,
                    backoff_seconds=self._backoff,
                )
            except httpx.HTTPError as exc:  # undecodable body, redirect loop
                log.warning("http_failed", provider="tcmb", error=repr(exc))
                raise _unavailable("request failed") from None
            if response.status_code == 404:
                continue  # holiday
            if response.status_code != 200:
                raise _unavailable(f"returned HTTP {response.status_code}")
            quote = _parse(response.content)
            if quote.date != at:
                raise _unavailable("sent the rate of another day")
            return quote
        raise _unavailable("has no rate for this day")


def _parse(content: bytes) -> FxQuote:
    try:
        return parse_usd_try(content)
    except ValueError as exc:
        log.warning("tcmb_unreadable", error=str(exc))
        raise _unavailable("sent an unreadable rate") from None


def _unavailable(reason: str) -> ProviderUnavailableError:
    return ProviderUnavailableError(f"tcmb {reason}", details={"provider": "tcmb"})
