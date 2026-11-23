# 0014 — Portfolio transaction log, realised result and dividends

Date: 2026-11-24 · Status: accepted

## Context
A position was one quantity and one average cost. Sales and dividends were lost.

## Decision
- Table `portfolio_transactions` (migration `0009`): `buy`, `sell`, `dividend`. The position row stays the source of truth for
  what is held; every entry updates it in the same database transaction and stores the position before and after.
- **Average cost** (`domain/ledger.py`, exact decimals): a buy moves the average, a sale realises `(price − average) × quantity`
  and leaves it. Selling everything deletes the position; the log remains. Fees and taxes are not included.
- Dividends are the amount received (no per-share figure, no currency conversion). They do not change quantity or cost and are
  not part of the realised result; both totals are per currency.
- Buys and sells of an asset are entered in date order and never in the future. A backdated trade would silently change the
  realised result of later ones.
- **Undo instead of edit**: `DELETE /portfolio/transactions/{id}` removes a dividend, or the latest trade of an asset, and restores
  the stored position. It is refused when the position was edited by hand since (`position_changed`).
- `PUT /portfolio/{symbol}` is unchanged and compatible: it sets a position (opening balance, correction, split) and is not a
  trade, so it writes no log entry.
- At most 5000 entries per device (`log_full`). Refusals are 422 with a `reason` the app translates.
- Mobile: tapping a portfolio row opens the drawer `holding.tsx` (position, entry form with the resulting amount, log with undo,
  link to the chart). Totals and closed positions are listed under the portfolio, otherwise their log would be out of reach.

## Rejected
- Deriving the position from the log: existing positions have no log, and `PUT` would have to invent entries.
- FIFO lots: more precise for tax purposes, which the app does not serve.

## Consequences
Restoring a backup overwrites positions; an undo of earlier trades is then refused if the position differs.

## Amendment 2026-11-24: backup
- The backup (ADR 0008) has an optional `transactions` list; `version` stays 1. Files without it restore as before, and older apps
  ignore it.
- An entry holds what was typed in and the position it started from. Amount, realised result and the position after it are
  computed again by `ledger`, so a file cannot state its own results. An impossible entry rejects the whole file.
- Entries are added as they are and do not move positions: the file states those itself.
- Identity: asset, kind, date, quantity, price, amount and time of entry. Equal entries are counted, so restoring a file again adds
  nothing, two identical entries stay two, and an undone entry comes back once. Export and restore hold the same lock as the log
  (one server process, as for the scheduler; several workers would need a unique key in the database).
- The log is ordered by date, time of entry and id, because a restore can add older entries after newer ones.
- The text has no line breaks and no empty fields: Android limits shared text to about 1 MB, which is roughly 2500 entries.
