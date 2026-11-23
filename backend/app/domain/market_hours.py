"""When a market's prices can change. Pure (the caller passes the time).

Weekends are known, public holidays are not: on a holiday a refresh just returns the same bars.
Windows end later than the closing bell because free price feeds are delayed by about 15 minutes.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.schemas.common import Market

_TR, _NY = ZoneInfo("Europe/Istanbul"), ZoneInfo("America/New_York")
_SESSIONS: dict[Market, tuple[ZoneInfo, time, time]] = {
    Market.BIST: (_TR, time(9, 55), time(18, 35)),
    Market.NASDAQ: (_NY, time(9, 30), time(16, 25)),
    Market.NYSE: (_NY, time(9, 30), time(16, 25)),
    # TEFAS publishes one unit price per day: no session.
}
IDLE_REFRESH = timedelta(hours=6)


def is_open(market: Market, now: datetime) -> bool:
    session = _SESSIONS.get(market)
    if session is None:
        return False
    zone, opens, closes = session
    local = now.astimezone(zone)
    return local.weekday() < 5 and opens <= local.time() <= closes


def session_date(market: Market, now: datetime) -> date | None:
    """Local date of the session in progress; None while the market is closed."""
    return now.astimezone(_SESSIONS[market][0]).date() if is_open(market, now) else None


def price_refresh_due(market: Market, now: datetime, last: datetime | None) -> bool:
    """Every run while the market is open, once after the close, then rarely."""
    return (
        last is None or is_open(market, now) or is_open(market, last) or now - last >= IDLE_REFRESH
    )
