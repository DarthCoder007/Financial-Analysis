"""USD/TRY from the central bank (TCMB), no key needed.

    GET https://www.tcmb.gov.tr/kurlar/today.xml  (verified 2026-11-23)
    <Tarih_Date Tarih="20.11.2026" ...><Currency Kod="USD"><Unit>1</Unit>
        <ForexBuying>50.4028</ForexBuying><ForexSelling>50.4936</ForexSelling>...

Indicative rates, one per working day around 15:30; weekends and holidays repeat the last one.
The buying rate is used in both directions (the usual choice for valuing foreign assets), so the
TRY and USD balances always describe the same amount.
"""

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime

import httpx
import structlog

from app.core.errors import ProviderUnavailableError
from app.providers.http import fetch_document

log = structlog.get_logger(__name__)

RATES_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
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
        try:
            return parse_usd_try(response.content)
        except ValueError as exc:
            log.warning("tcmb_unreadable", error=str(exc))
            raise ProviderUnavailableError(
                "tcmb sent an unreadable rate", details={"provider": "tcmb"}
            ) from None
