"""Rewrites app/data/us_stocks.json: US-listed companies above a market value, largest first.

Usage (from backend/): uv run python -m app.scripts.build_us_stocks

The list is a snapshot (names and listings change slowly); prices are never taken from it. Codes
that are not plain common shares (preferred shares, units, warrants) are left out.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yfinance as yf
from yfinance import EquityQuery

OUT = Path(__file__).resolve().parents[1] / "data" / "us_stocks.json"
MIN_MARKET_VALUE_USD = 5e9
PAGE = 250
_CODE = re.compile(r"^[A-Z]{1,5}(-[A-Z])?$")
_MARKET = {"NMS": "NASDAQ", "NYQ": "NYSE"}


def screen() -> list[dict[str, Any]]:
    query = EquityQuery(
        "and",
        [
            EquityQuery("eq", ["region", "us"]),
            EquityQuery("is-in", ["exchange", *_MARKET]),
            EquityQuery("gt", ["intradaymarketcap", MIN_MARKET_VALUE_USD]),
        ],
    )
    found: list[dict[str, Any]] = []
    total = 1
    while len(found) < total:
        page = yf.screen(
            query, size=PAGE, offset=len(found), sortField="intradaymarketcap", sortAsc=False
        )
        rows = page["quotes"]
        if not rows:
            break
        total = page["total"]
        found.extend(rows)
    return found


def main() -> None:
    stocks: dict[str, str] = {}
    for row in screen():
        code = str(row.get("symbol", ""))
        market = _MARKET.get(str(row.get("exchange")))
        name = row.get("longName") or row.get("shortName")
        if market is None or not name or row.get("quoteType") != "EQUITY":
            continue
        if _CODE.fullmatch(code):
            stocks.setdefault(f"{market}:{code.replace('-', '.')}", " ".join(str(name).split()))
    if len(stocks) < 500:
        raise SystemExit(f"only {len(stocks)} stocks: the list was not written")
    document = {
        "source": "Yahoo Finance screener, market value above 5 billion USD",
        "created": f"{datetime.now(UTC):%Y-%m-%d}",
        "stocks": [{"symbol": s, "name": n} for s, n in stocks.items()],
    }
    text = json.dumps(document, ensure_ascii=False, indent=1) + "\n"
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(stocks)} stocks to {OUT}")


if __name__ == "__main__":
    main()
