# ADR 0008 — Price and RSI alerts, morning digest, backup

- Status: accepted
- Date: 2026-11-23

## Context
Users want to be told when an asset crosses their own threshold, want the night's developments in one notification, and need
a way to move their lists to another phone. There is no account and no push service (ADR 0006).

## Decision

### Price and RSI alerts (`/price-alerts`)
- Kinds `price_above`, `price_below`, `rsi_above`, `rsi_below` (RSI 14 of daily bars). At most 50 waiting alerts per device
  (`PRICE_ALERTS_MAX_ITEMS`); the same condition cannot wait twice (partial unique index).
- The server checks after every watchlist refresh (`PRICE_REFRESH_MINUTES`, 10). Symbols with a waiting alert are refreshed
  as well. An alert fires **once**; bars older than the one it was created on are ignored.
- A condition that is already met is refused (422 `already_met` with the current value), otherwise it would fire at once.
- A fired alert appears in `GET /alerts` as `price_alert` for 24 hours and is deleted after 30 days. The app always shows it
  as its own notification; only radar and KAP events are combined into a summary.
- Wording: "Fiyat alarmı / eşik", never "hedef fiyat" (a target price would read as advice).

### Morning digest (`/digest`)
- Cron Mon–Fri, every 10 minutes between 09:30 and 12:00 (Europe/Istanbul), once per device and day. The repeats catch a
  server that was started late; until 10:15 the job waits for prices that could not be loaded.
- Facts: last US session (S&P 500 and Nasdaq 100 through SPY and QQQ, and the device's US assets) and important or material
  KAP disclosures of its BIST assets since 18:00 of the previous working day. Bulk prices come from yfinance so that the
  Twelve Data quota is untouched.
- Text: Haiku (`digest.v1`, effort low), at most three bullets. Devices with the same assets share one text
  (`DIGEST_LLM_MAX_PER_RUN`). Only symbols, closing prices and disclosures are sent: no device id, quantity or cost.
- Guards: forbidden phrases, numbers must be in the input, each percentage must belong to the named asset and direction, no
  predictions. One correction, then template text (`ai_generated: false`).
- Delivered as one notification through `GET /alerts` (`digest`, offered for 8 hours), readable for 7 days, deleted after 30.

### Backup (`/backup`, `/backup/restore`)
- JSON (`finance-app-backup`, version 1) with watchlist symbols and positions; alerts and reports are not included.
- Export: share sheet or clipboard. Restore: paste. Text around the JSON and typographic quotes are tolerated.
- Restoring merges and is all or nothing: nothing is deleted, a position of the same asset is replaced, invalid symbols or a
  full list reject the whole backup. The file is not encrypted; the app says so.
- New dependency `expo-clipboard` (Expo SDK module). A file picker was not added: pasting needs no storage permission and no
  further native modules.

## Consequences
- Notifications depend on the phone's check (about 15 minutes in the background) and on a server that runs in the morning.
- Prices can be delayed and are sampled; a spike between two checks is missed. RSI uses the unfinished daily bar.
- A stock split moves the price and can fire an alert.
- Public holidays are not modelled: a digest can be written on a Turkish one, and after a US one it has no closing prices.
