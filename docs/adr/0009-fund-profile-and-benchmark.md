# ADR 0009 — TEFAS fund profile and benchmark

- Status: accepted
- Date: 2026-11-23

## Context
Fund screens showed a price and indicators only. Founder, category, risk value, number of investors, size, asset allocation
and a comparison with USD/TRY and BIST 100 were missing.

## Decision

### Profile (`GET /assets/{symbol}/fund-profile`, TEFAS only)
- Source: the public page `https://www.tefas.gov.tr/tr/fon-detayli-analiz/{CODE}`. TEFAS's robots.txt allows it and
  disallows `/api/`. The page is server-rendered and carries its data as JSON inside the Next.js stream. (The price service
  used since Phase 2 is below `/api/`; this decision does not extend that use.)
- Every field is read and checked on its own: a missing or implausible one is null, the others stay. The fund code in the
  data must be the requested one. 404 is `SYMBOL_NOT_FOUND`; an unreadable page is a 503. Prices and indicators do not
  depend on the page.
- Cached for 6 hours (`FUND_PROFILE_CACHE_TTL_SECONDS`), at most 3 days during an outage.
- TEFAS publishes no founder field. The founder is the beginning of the fund's title up to "PORTFÖY" or "A.Ş."; otherwise it
  is null. The app says so.
- About 60 published asset types are grouped into 13 plain ones (`domain/fund_allocation.py`); at most five are shown, the
  rest is "Diğer". When the shares do not add up to the whole fund (95–105%) no allocation is shown. Negative shares (borrowed money) are kept.

### Benchmark (`GET /assets/{symbol}/fund-benchmark`, TEFAS only)
- Periods 1mo/3mo/6mo/1y with the same windows as the price chart (first price on or after the start). TEFAS's own returns
  agree to 0.01 points whenever both windows start at the same price (live test). A period the fund has no prices for is left
  out, also for a fund without a price in the last 10 days.
- **Valuation days.** A TEFAS price dated D is the fund's value at the previous close: daily returns of BIST funds correlate
  0.93 with the index one session earlier and 0.02 on the same day. USD/TRY and BIST 100 are therefore read on the last index
  session before each price date (previous weekday without index data). This also leaves out today's unfinished index bar.
- USD/TRY: TCMB's archive (`/kurlar/YYYYMM/DDMMYYYY.xml`, forex buying rate, last working day on holidays), kept for 30 days.
  BIST 100: `BIST:XU100` from the price service, a price index **without dividends**; the app says so.
- A failing benchmark only empties its own column.
- Only figures: no ranking, no wording that judges the fund. One neutral hue is used for the allocation and the risk scale.

## Consequences
- The page can change at any time; then the profile is unavailable until the parser is adapted.
- Equity funds are compared with an index without dividends, which flatters the fund slightly.
- TEFAS data is for personal use. A public release needs licensed data.
