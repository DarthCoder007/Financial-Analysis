# 0022 — Period profit/loss, portfolio news, drag sorting and a pure black theme

Date: 2026-11-26 · Status: accepted

## Context
Phase 5 of v2 makes the result of the portfolio easier to see. People asked for profit/loss over a day, a week and a month, not
only since purchase, and for a way to see quickly how the portfolio is doing. They also asked for news about their own assets, a
watchlist they can order, and a black theme for OLED screens. As before: numbers come from code, no new model call, no advice.

## Decision
### Period profit/loss (`app/portfolio/performance.py`, `GET /api/v1/portfolio/performance`)
- Pure functions over daily closes (`PriceService.get_recent`, 6 months), the position and its transaction log. For a period
  that starts at the close of `since`: `pnl = value now − value at since − buys + sells + dividends`, using the transactions dated
  after `since`. The quantity at `since` is the current quantity with the period's buys taken out and its sells put back. The base
  of the ratio is the value at `since` plus the period's buys.
- `since`: day = the previous session of that asset (the same as its daily change), week = 7 calendar days, month = 30 calendar
  days. The total is value − cost, the same number as `GET /portfolio`.
- Quantity with no logged buy in the period counts as held at `since`. A position typed in today with an old average cost is
  therefore marked to market: its earlier gain is not shown as today's. A first version counted such positions from their entry
  (their cost was treated as a buy in the period). Local data showed that this made the whole gain look like a daily gain, so it
  was dropped. `entered` counts only logged buys inside the period.
- Books in TL and USD at the one TCMB rate that `combined` uses. Without a rate there is one book per currency. Positions without
  a price are left out (`unpriced`), other currencies too (`unconverted`). Commissions and taxes are not known.
- A separate module, because `transactions.py` already imports from `portfolio.service`.

### Portfolio news (`GET /api/v1/news/portfolio`)
- `NewsQuery.symbols` matches news tagged with any of the open positions, in all regions. An empty portfolio gives an empty page
  without a query. The response is the same `NewsPage` as the feed, with the same cursor.

### Mobile
- Portfolio card: value, a `Günlük | Haftalık | Aylık | Toplam` segment and the net profit/loss of the period, as an amount and a
  %, on a soft direction-coloured background. A line under it says what the period covers. The radar header shows the same
  portfolio % (`PnlBadge`); tapping it opens the portfolio half of the home tab through a small store (`lib/homeSection.ts`).
- Asset detail: the invalidation box and a bordered "Esvex AI Özeti" box move right under the chart. The box says that the text is
  written by AI and that its numbers come from code; it never names a human editor. On 1G, hour marks (10:00, 13:00 …) are placed
  under the chart at the first bar of each hour, at least 60 px apart. The scrub label shows the date and the time.
- News: a "Portföyüm" chip next to "Önemli" switches the feed to the endpoint above.
- Watchlist sorting: press and hold a row (320 ms), then drag it. This is an RNGH pan with `activateAfterLongPress`. Before the
  hold ends the list scrolls as usual; while a row is lifted the list does not scroll. Neighbours spring aside. The lifted cell is
  raised with a custom `CellRendererComponent`, because zIndex only works between sibling cells. The order is kept on the device
  (`finance.watchlist.order.v1`). New assets come first, as on the server. Sorting works only with the "Tümü" filter. Screen
  readers get "Yukarı/Aşağı taşı" actions.
- "Sinyal Doğruluk Karnesi": a compact, collapsible box at the bottom of the watchlist. It uses the radar's existing
  `/radar/performance` request and shows the 5 and 10 trading day hit rates, with a link to the full scorecard on the radar tab.
  The spec called 10 trading days "monthly"; it is two weeks, so the box says "2 haftalık · 10 işlem günü".
- Theme `amoled` ("Saf Siyah (AMOLED)"): background `#000000`, cards `#0B0D10`, otherwise the Koyu colours. Every text token
  is at least 5:1 on every surface. That makes seven themes.

## Consequences
- No migration, no new model call. Tests: 9 unit tests for the math, endpoint tests for both routes, both added to the disclaimer
  contract test.
- The performance call reads 6 months of daily bars per position, from the same cache as the portfolio. It is limited to 8 at a
  time and a 12 s budget.
- The drag does not scroll the list by itself at its edges; a long list is sorted in steps. Checked on the web only, not on a
  physical phone.
