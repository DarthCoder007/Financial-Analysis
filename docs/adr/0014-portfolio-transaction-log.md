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
The backup (ADR 0008) does not contain the log yet. Restoring a position overwrites it; an undo of earlier trades is then refused.
