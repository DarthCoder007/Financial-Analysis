"""USD/TRY for showing balances in one currency."""

from datetime import timedelta

from app.core.cache import LastGood
from app.core.errors import ProviderUnavailableError
from app.providers.base import SOURCE_LABEL
from app.providers.tcmb import FxQuote, TcmbClient
from app.schemas.portfolio import FxRate
from app.services.price_service import Clock

MAX_AGE = timedelta(days=7)
# The rate is an extra: a slow central bank must not hold up the portfolio.
BUDGET_SECONDS = 4.0


class FxService:
    def __init__(self, tcmb: TcmbClient, *, ttl_seconds: int, clock: Clock) -> None:
        self._quotes: LastGood[FxQuote] = LastGood(
            tcmb.usd_try, ttl=timedelta(seconds=ttl_seconds), max_age=MAX_AGE, clock=clock
        )

    async def usd_try(self) -> FxRate | None:
        """None when the rate is unknown (the portfolio then has separate totals only)."""
        try:
            quote, _ = await self._quotes.get(BUDGET_SECONDS)
        except ProviderUnavailableError:
            return None
        return FxRate(pair="USD/TRY", rate=quote.rate, date=quote.date, source=SOURCE_LABEL["tcmb"])
