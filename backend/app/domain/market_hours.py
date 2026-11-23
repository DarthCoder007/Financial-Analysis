"""When a market's prices can change. Pure (the caller passes the time).

Weekends are known, public holidays are not: on a holiday a refresh just returns the same bars.
Windows end later than the closing bell because free price feeds are delayed by about 15 minutes.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from app.schemas.common import Market

_TR, _NY = ZoneInfo("Europe/Istanbul"), ZoneInfo("America/New_York")
_SESSIONS: dict[Market, tuple[ZoneInfo, time, time]] = {
    Market.BIST: (_TR, time(9, 55), time(18, 35)),
    Market.NASDAQ: (_NY, time(9, 30), time(16, 25)),
    Market.NYSE: (_NY, time(9, 30), time(16, 25)),
    # TEFAS publishes one unit price per day: no session.
}
IDLE_REFRESH = timedelta(hours=6)


def local_date(market: Market, at: datetime) -> date:
    """Exchange-local date (UTC date for markets without sessions)."""
    session = _SESSIONS.get(market)
    return at.astimezone(session[0] if session else UTC).date()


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


def last_session(market: Market, now: datetime) -> date:
    """Local date of the last weekday whose session has ended (UTC date without sessions)."""
    session = _SESSIONS.get(market)
    if session is None:
        return now.date()
    zone, _, closes = session
    local = now.astimezone(zone)
    day = local.date() if local.time() > closes else local.date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def completed_bars(bars: pd.DataFrame, market: Market, now: datetime) -> pd.DataFrame:
    """Daily bars without the one of the session in progress (its volume is partial)."""
    day = session_date(market, now)
    if day is None or bars.empty or bars.index[-1].date() < day:
        return bars
    return bars.iloc[:-1]
