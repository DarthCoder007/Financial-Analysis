# 0004 — Licensed price providers with automatic fallback

Date: 2026-11-23 · Status: accepted

## Context
yfinance is free but unofficial: BIST is 15 minutes late and US quotes carry no guarantee. EODHD and Twelve Data were
requested as faster sources, with yfinance as an invisible fallback.

## Findings (documentation and live demo-key calls, 2026-11-23)
- **EODHD does not list Borsa Istanbul** (`exchanges-list`, 70 exchanges). US live prices are 15–20 minutes late and
  intraday bars appear 2–3 hours after the close. It is therefore slower than yfinance for US prices; its gain is an
  official source and company news.
- **Twelve Data** has real-time US equities on every plan (free: 8 credits/minute, 800/day). Borsa Istanbul is end-of-day
  only, from the Grow plan up. `end_date` is exclusive.
- AAPL, one year daily and ten years weekly: closes of both differ from yfinance by at most 0.02%.

## Decision
- `PRIMARY_MARKET_PROVIDER=auto` prefers Twelve Data, then EODHD, by available key. The chain is primary → yfinance. Both
  serve US only; BIST stays on yfinance. `EODHD_BIST_EXCHANGE` opens BIST if EODHD ever adds it.
- `ProviderChain` falls back on errors and on incomplete data (history limit of a plan, missing current session).
- Licensed adapters fail fast (6 s, no retry while throttled) and pause after quota, key or network errors. State is in
  process memory, like the other caches.
- Both use split and dividend adjusted prices (EODHD scaled with adjusted_close/close), because indicators and the
  calibrated scoring were built on adjusted data. Weekly bars are aggregated from daily ones.
- `is_realtime` means a contractual real-time feed, fetched during the session. yfinance never claims it.
- Only opening an asset reloads a real-time price every minute; lists keep the 10-minute refresh, or a watchlist would
  use up a per-minute quota.

## Consequences
- The source of a symbol can change between requests (quota); the app shows it on every price.
- News from EODHD costs 10 calls per symbol per hour; the free plan (20 calls/day) is not enough for it.
- Displaying licensed data to third parties needs a display licence from the provider.
