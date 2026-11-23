"""What happened overnight: US closes and new KAP disclosures. Pure (the caller passes the data and
the time).

Every number and line the LLM sees is written here; `template_bullets` is the text without it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from app.schemas.digest import DigestClose, DigestDisclosure

TZ_TR = ZoneInfo("Europe/Istanbul")
SEND_AT = time(9, 30)
GIVE_UP_AT = time(12, 0)  # later it is no longer a morning summary
RETRY_UNTIL = time(10, 15)  # until then a digest waits for prices that could not be loaded
NIGHT_STARTS = time(18, 0)  # BIST close
BULLETS = 3
MAX_FOLLOWED = 6  # biggest moves told to the LLM
TEMPLATE_CODES = 3

# General market, as the index funds every US provider serves.
BENCHMARKS: dict[str, str] = {"NYSE:SPY": "S&P 500", "NASDAQ:QQQ": "Nasdaq 100"}


@dataclass(frozen=True, slots=True)
class Night:
    """Period one digest covers."""

    day: date  # Europe/Istanbul, the day it is sent
    since: datetime
    until: datetime
    us_session: date  # weekday before; on a US holiday there is no such bar


@dataclass(frozen=True, slots=True)
class Disclosure:
    item: DigestDisclosure
    label: str  # sentiment computed earlier, or "unscored"
    summary: str | None


@dataclass(frozen=True, slots=True)
class Facts:
    closes: list[DigestClose]  # general market first, then followed assets, biggest move first
    disclosures: list[Disclosure]  # most important first
    follows_bist: bool

    @property
    def empty(self) -> bool:
        return not self.closes and not self.disclosures


def night_for(now: datetime) -> Night | None:
    """None outside the sending hours (working days 09:30-12:00)."""
    local = now.astimezone(TZ_TR)
    day = local.date()
    if day.weekday() >= 5 or not SEND_AT <= local.time() < GIVE_UP_AT:
        return None
    previous = day - timedelta(days=3 if day.weekday() == 0 else 1)
    return Night(
        day=day,
        since=datetime.combine(previous, NIGHT_STARTS, TZ_TR),
        until=datetime.combine(day, SEND_AT, TZ_TR),
        us_session=previous,
    )


def may_wait(now: datetime) -> bool:
    return now.astimezone(TZ_TR).time() < RETRY_UNTIL


def session_close(bars: pd.DataFrame, session: date) -> tuple[float, float] | None:
    """Close and change of that session; None when the market was closed."""
    close = bars["close"].dropna()
    close = close[close.index <= pd.Timestamp(session, tz="UTC")]
    if len(close) < 2 or close.index[-1].date() != session or close.iloc[-2] <= 0:
        return None
    return float(close.iloc[-1]), float(close.iloc[-1] / close.iloc[-2] - 1)


def percent(change: float) -> str:
    """Magnitude only: "%1,20"."""
    return f"%{abs(change) * 100:.2f}".replace(".", ",")


def sign(change: float) -> int:
    """Of the displayed value."""
    return 0 if percent(change) == "%0,00" else 1 if change > 0 else -1


def _moved(change: float) -> str:
    if (s := sign(change)) == 0:
        return "değişmedi"
    return f"{percent(change)} {'yükseldi' if s > 0 else 'düştü'}"


def _signed(change: float) -> str:
    return {0: "", 1: "+", -1: "-"}[sign(change)] + percent(change)


def code(symbol: str) -> str:
    return symbol.partition(":")[2]


def escape(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›").replace('"', "'")


def render_context(facts: Facts) -> list[str]:
    """Input of the LLM, one line per fact. Contains no personal data (no amounts, no device)."""
    benchmarks = [c for c in facts.closes if not c.followed]
    followed = [c for c in facts.closes if c.followed][:MAX_FOLLOWED]
    lines = [f"ABD piyasası: {c.name} son kapanışta {_moved(c.change_1d)}." for c in benchmarks]
    lines += [
        f"Takip edilen ABD varlığı {code(c.symbol)} ({escape(c.name)}) son kapanışta "
        f"{_moved(c.change_1d)}."
        for c in followed
    ]
    for d in facts.disclosures:
        text = escape(d.item.title + (f" | {d.summary}" if d.summary else ""))
        lines.append(f'<news code="{code(d.item.symbol)}" sentiment="{d.label}">{text}</news>')
    if facts.follows_bist and not facts.disclosures:
        lines.append(NO_KAP_FACT)
    return lines


NO_KAP_FACT = "Takip edilen BIST varlıkları için gece önemli yeni KAP bildirimi yayımlanmadı."


def template_bullets(facts: Facts) -> list[str]:
    benchmarks = [c for c in facts.closes if not c.followed]
    followed = [c for c in facts.closes if c.followed]
    bullets: list[str] = []
    if followed:
        if benchmarks:
            parts = ", ".join(f"{c.name} {_signed(c.change_1d)}" for c in benchmarks)
            bullets.append(f"ABD kapanışı: {parts}.")
        parts = ", ".join(
            f"{code(c.symbol)} {_signed(c.change_1d)}" for c in followed[:TEMPLATE_CODES]
        )
        rest = len(followed) - TEMPLATE_CODES
        more = f" ve {rest} varlık daha" if rest > 0 else ""
        bullets.append(f"Listenizdeki ABD varlıkları: {parts}{more}.")
    else:
        bullets += [f"{c.name} son ABD kapanışında {_moved(c.change_1d)}." for c in benchmarks]
    if codes := list(dict.fromkeys(code(d.item.symbol) for d in facts.disclosures)):
        shown = ", ".join(codes[:TEMPLATE_CODES]) + (" ve diğerleri" if codes[3:] else "")
        bullets.append(f"KAP'ta {len(facts.disclosures)} yeni bildirim: {shown}.")
    elif facts.follows_bist:
        bullets.append("Listenizdeki BIST varlıkları için gece önemli yeni KAP bildirimi yok.")
    return bullets[:BULLETS]


def pick_disclosures(
    rows: Sequence[tuple[Disclosure, bool, float]], limit: int
) -> list[Disclosure]:
    """(disclosure, financially material, |score|): the most important ones, once each."""
    ranked = sorted(
        rows, key=lambda r: (r[1], r[2], r[0].item.published_at, r[0].item.symbol), reverse=True
    )
    unique: dict[str, Disclosure] = {}
    for d, _, _ in ranked:
        unique.setdefault(d.item.url, d)
    return list(unique.values())[:limit]
