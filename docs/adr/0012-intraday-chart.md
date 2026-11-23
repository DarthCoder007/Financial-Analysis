# 0012 — Intraday chart of the last trading day and near-term figures

Date: 2026-11-24 · Status: accepted

## Context
The shortest chart was one month. Users want to see the current session, and switching ranges must not flash or jump.

## Decision
### API (`GET /assets/{symbol}/prices`, additive)
- New ranges `1d` and `1wk`; new intervals `5m` and `15m`, which only exist together with `range=1d`. `1d` with the default
  interval means 5-minute bars; if a source has none for a thinly traded asset, 15-minute bars are served.
- `range=1d` is the last trading day **that has bars**, so it is not empty at night, on weekends or during holidays. `1wk` counts
  seven days back from the last bar for the same reason.
- No indicator warm-up. Indicators reject `range=1d`; RSI and MACD of 5-minute bars would not be comparable with the report.
- Minute bars are cached for 60 s while the session is open (`PRICE_REALTIME_TTL_SECONDS`), on every feed.
- TEFAS → 422 `MARKET_NOT_SUPPORTED`. EODHD is skipped for minute bars (they appear hours after the close).

### `PriceSeries.intraday` (range 1d only)
- `previous_close`: the official daily close before the session; if the daily feed lags, the last bar of the day before.
- `last_price`: last bar; after the session the official close, which includes the closing auction. High and low include it too.
- `intraday_vwap`: typical price weighted by volume; `null` for indices, which have none.
- `support` / `resistance`: nearest levels of `scoring.key_levels` on daily bars, the same rule as in the report.
- `momentum`: move of the last hour **and** position to the VWAP, both beyond 8 % of the daily ATR(14) in the same direction;
  otherwise neutral. It is descriptive and not part of any score (ADR 0002).
- Daily figures come from the bars the watchlist already caches, so an open chart costs one request a minute. Without them the
  chart is served with empty reference figures.
- `PriceSeries` now carries `disclaimer`.

### Mobile
- Ranges `1G 1H 1A 3A 6A 1Y`; funds have no `1G`. `1H` uses hourly bars. `5Y` left the selector (six segments are what fits into
  320 px with 44 px targets); the server still serves it.
- The previous range stays on screen while the next one loads, then both crossfade; the height is fixed and a thin line under the
  selector shows the request. With "reduce motion" the change is immediate.
- The price header uses one stable daily query, so it does not change with the range. If hourly bars are from a newer day than the
  daily bar (Yahoo sometimes lacks the BIST bar at night), the newer price is shown.
- `1G`: dashed previous close, thin VWAP line, and one row (momentum, change since the previous close, distance to support and
  resistance). RSI and MACD explain that they are not computed for this range.

## Consequences
BIST minute bars are Yahoo's and 15 minutes late; the provenance label says so. Twelve Data spends one credit a minute per open
US chart during the session.
