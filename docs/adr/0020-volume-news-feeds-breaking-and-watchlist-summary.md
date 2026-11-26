# 0020 — Volume chart, wider news feeds, breaking alerts and the watchlist news summary

Date: 2026-11-26 · Status: accepted

## Context
Phase 3 of v2 asks for traded volume under the price chart, more reliable Turkish and US news, an alert for important developments of
followed assets, and a short AI summary of the last day's news about the watchlist, opened from a floating button on the home screen.
The rules of the project still hold: numbers come from code, text from the model, a budget guard caps model spending, and nothing reads
as advice.

## Decision
### Volume
- `/assets/{symbol}/prices` already carried `v`. Live check (2026-11-26): BIST daily, hourly, 5-minute and weekly bars and US stocks and
  leveraged ETFs (Twelve Data, yfinance) all have volume; funds have none.
- Yahoo reports 0 for the first hour of a BIST session although the price moves. `wire_volume` turns 0 on a moving bar, NaN and
  negative values into `null`; a flat bar without trades keeps 0.
- Mobile `VolumeChart` shares the bar slots, zoom and scrub of the price chart, so a day lines up across both. A tap pins a bar (another
  tap on it releases it) and shows its volume. Short labels use `Mr` for billions, since "B" reads as *bin* (thousand) in Turkish.
- Funds get `FundSizeCard` (fund size and number of investors from the existing fund profile) instead of a volume chart.

### Feeds and duplicates
- General RSS feeds grew from 8 to 18 (list and the sources left out on purpose in `news/sources.py`). Each was probed live; all return
  recent items. Seeking Alpha's Market Currents tags each item with tickers; up to three are kept and only known US symbols are tagged,
  so a roundup tags nothing.
- More wires repeat the same story with labels. `dedup_title` strips agency prefixes ("Exclusive-", "SON DAKİKA:", "Flaş") and source
  suffixes (" - Reuters" …) before the 36-hour title match; more tracking parameters are dropped from URLs.
- Cost: untagged general items are scored too; the estimate is about 35 more Haiku sentiment calls a day, inside the daily budget.

### Breaking alerts
- Only scored, material items of followed or held assets from the last 24 hours. A critical KAP disclosure (high importance, at most two
  companies) or a single-company news item with |score| ≥ 0.5 and confidence ≥ 0.6. At most two per asset and five in total.
- No new model call. When the model is off nothing is scored, so the band stays empty: we prefer no alert to an unweighted one.
- The band is dismissed per item and per device (local storage); a tap opens the asset.

### Watchlist summary
- Watchlist only: the summary answers "what happened to what I follow", and the portfolio has its own screens.
- Code picks at most 12 items (at most 4 per asset, so one busy asset does not crowd out the others), weighted KAP-high > KAP > material
  > rest, without roundups and duplicates. Haiku writes at most 4 bullets that cite the items by short references; the guard rejects
  numbers not in the input, predictions, advice words, links, missing asset codes, repeats and more than two bullets per asset. Any
  failure falls back to one template bullet per asset and says why.
- Cache keyed by the asset list and item ids (20 minutes, template 5), a per-day call cap (150) on top of the global budget guard.
- First live run: four bullets in 4–7 s; it spread over THYAO, KRDMD and NVDA after the per-asset cap and guard were added (before,
  all four were about NVDA).

## Consequences
- No migration. Two endpoints, one prompt (`watchlist_summary.v1`), three settings (`WATCHLIST_SUMMARY_*`).
- The floating button sits under the radar banner when that banner is shown; the radar banner is dismissible.
- Not tried on a physical phone; `formSheet` detents apply on native only (the web shows a full-page modal).
