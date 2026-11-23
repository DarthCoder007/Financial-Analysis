# ADR 0007 — Exchange rate, combined balance and BIST key figures

- Status: accepted
- Date: 2026-11-23

## Context
The portfolio showed TRY and USD totals side by side, and BIST assets had no company figures. Both need new data, free and
without a key.

## Decision

### USD/TRY from TCMB
- `https://www.tcmb.gov.tr/kurlar/today.xml`, field **ForexBuying** (döviz alış), in both directions, so the TRY and USD
  balances always describe the same amount. It is an indicative rate, published once per working day around 15:30; the app
  shows its date and source.
- The rate is cached for an hour (`FX_CACHE_TTL_SECONDS`). When TCMB is down the last rate is used for at most 7 days; without
  one `combined` is empty, `fx` is null and the app shows the separate totals. A request waits at most 4 seconds for it.
- The XML is parsed with the standard library after decoding it and refusing a document type (no entities, hence no
  expansion attack); the rate must be plausible.

### Combined balance
- Computed on the server from unrounded values, once in TRY and once in USD (`Portfolio.combined`). `totals` stay unconverted.
- Cost is converted at the **same** rate as the value. The purchase date's rate is not known, so the profit/loss is that of
  the assets and does not contain currency gains; the app says so next to the rate.
- Other currencies are left out and counted (`unconverted`). The choice of currency is stored on the phone.

### P/E, P/B, market value (`GET /assets/{symbol}/fundamentals`, BIST only)
- Source: İş Yatırım's public overview page, one download for all ~630 companies, kept for 6 hours
  (`FUNDAMENTALS_CACHE_TTL_SECONDS`), at most 3 days during an outage. robots.txt allows the page; the JSON services below
  `/_layouts/` are disallowed there and are not used.
- Columns are found by their headings and at least 100 companies must be present; otherwise the page counts as unavailable.
- The source marks ratios below 0 or above 40 as "A/D"; the API returns null and lists them in `not_meaningful`.
- Fallback: `yfinance` `info`. It divides a TRY price by figures in the **reporting** currency: THYAO (reports in USD) had
  P/B 19.1 instead of 0.4. Its ratios are therefore used only when `financialCurrency` is TRY; the market value always.
- The figures are shown without any judgement (no "cheap"/"expensive"), with source, closing price and financial period.
- No new dependency (`html.parser`, `xml.etree`).

## Consequences
- The balance does not move with the exchange rate during the day, and prices and rate can be of different moments.
- The figures refer to the previous close and have one decimal. The page can change at any time; then Yahoo answers with
  fewer figures until the parser is adapted.
- Both İş Yatırım and Yahoo data are for personal use. A public release needs licensed data.
