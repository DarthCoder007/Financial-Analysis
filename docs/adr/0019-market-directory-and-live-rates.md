# 0019 — Market directory and live rates

Date: 2026-11-26 · Status: accepted

## Context
The app only showed what somebody already followed. The directory lists everything (BIST, US, TEFAS, leveraged products, rates) with a
price, a direction and one plain sentence per row, for people who know nothing about the market. Scrolling must not cost anything: no
language model, no request per symbol.

## Decision
### Sources (probed live, 2026-11-25/26)
- **Stocks and leveraged products:** Yahoo "spark", 20 symbols per request, six months of daily closes (`providers/yahoo_spark.py`).
  A full scan of 2 110 symbols takes 5–10 s. Closes only: no RSI from highs and lows, no volume history.
- **BIST list:** the KAP company directory. Every code of a company is listed (KRDMA/B/D). Companies the price source does not know
  (leasing, asset lease, unlisted banks; about 130 of 756) are dropped and asked for again after a day.
- **US list:** `app/data/us_stocks.json`, 1 304 companies above 5 billion USD, rebuilt by `app.scripts.build_us_stocks`. Not literally
  every US stock.
- **Funds:** one public page of TEFAS (`/tr/fon-getirileri`) lists all funds with returns; the 1 077 that can be bought on TEFAS are
  shown. The price and daily change come from a fund's own public page, only for rows on screen, kept for six hours. The JSON services
  below `/api/` are not used (robots.txt, ADR 0009).
- **Rates:** Yahoo, one request. Fallback for currencies: TCMB (one rate per working day). Gold and silver are the nearest COMEX future;
  grams are computed with USD/TRY / 31.1034768. Jewellers' prices differ, the screen says so. Twelve Data is not used: its free quota
  belongs to the US prices.

### Direction and sentence
- `domain/trend.py`: close above its 20 and 50 day averages with a rising 20 day average is bullish, the mirror image bearish, the rest
  sideways. Funds: last month at least ±1 % and the last three months in the same direction.
- The labels are "Artışa Meyilli / Yatay / Azalışa Meyilli" as requested. They describe past prices; the screen states that they say
  nothing about the future, and every response carries the disclaimer. Their value as a signal was not measured.
- The sentence is a template (`directory/text.py`), tested against the forbidden phrases.
- The raw feed is not adjusted for some splits (DUNYH on 2026-11-25: 109.10 -> 13.50). A one-day step outside 0.75–1.3 (BIST) or 0.4–2.5
  (US) cuts the history: no daily change and no direction instead of a loss nobody had. A fund return below -70 % is dropped likewise.

### Serving
- `SnapshotBoard` keeps rows in memory (no migration): reloaded when the market can have moved and the row is older than 15 minutes, old
  rows are served while that happens. One load per symbol at a time, three batches at once, ten minutes of silence after a 429.
- A page waits up to 6 s for unknown rows, then answers `pending`. A trend filter needs all rows: it waits up to 9 s for a first scan and
  reports `coverage`. The scheduler keeps the board warm (`DIRECTORY_REFRESH_MINUTES`).
- Rates are not assets: they have no detail screen (`detail_available=false`), a tap selects them in the converter.
- BIST leverage (VİOP, warrants) is an information card, not a list: no source of the app covers it.

## Consequences
- Yahoo and the TEFAS pages are unofficial: personal use only, no guarantee. Without Yahoo the lists stay, with the last prices.
- The board is lost on a restart; the first scan takes seconds.
- `/assets/search` still lists one code per company and 62 seed funds: it was not part of this change.
