# 0005 — Signal radar and personal portfolio

Date: 2026-11-23 · Status: accepted

## Context
The app only analysed an asset that the user opened. Phase 4B adds a background scan that explains why an asset
deserves a look, and a portfolio with cost and profit/loss per device.

## Decision
### Radar
- **Descriptive, not predictive.** ADR 0002 found no directional skill in the technical score (rank IC ≈ 0.01). Signals
  say what matches now; the texts may not predict (`radar/summaries.py` rejects price targets, future-tense price verbs
  and opportunity wording). Directions read "Yükseliş Kurulumu" / "Düşüş Riski", never buy or sell.
- **Rules decide, the LLM only words it.** `radar/rules.py` is pure and versioned (`radar.v1`). Haiku writes two sentences
  from given facts for medium and high priority; a template is always stored first and stays when the LLM is off, fails
  or breaks a guard. Single chart events (low priority, the majority) keep the template.
- **Priority:** high = score and news agree; medium = important disclosure / strong news, or two chart events; low = one
  chart event.
- **News is a catalyst of one company only.** An item has a single sentiment score, so an article about several companies
  says nothing reliable about each ("Google's chip plan is bad news for Broadcom" is not bad news for Alphabet). News
  must be tagged with exactly one asset; a KAP disclosure with at most two.
- **No repeats.** One open row per symbol and direction (`uq_radar_signals_open`). A row is updated while its rules match,
  ends when they stop, and is reopened if the same fingerprint matches again within three days (daily bars flicker during
  a session). `alert_at` moves only on detection and when the priority rises.
- **A failed price load is not "no signal":** technical state unknown keeps technical rows; rows unconfirmed for 24 hours
  are not served.
- **Quota:** scans never use metered providers (`bulk=True` skips Twelve Data and EODHD). US universe symbols get
  per-ticker news feeds only when someone follows them; otherwise general feeds and tags.
- Universe: BIST 30 (Q4 2026, checked 2026-11-23; changes quarterly) + the curated US list + every followed or held asset.

### Portfolio
- One row per device and symbol (quantity, average cost). No transactions, tax, commission or dividends.
- Totals are per currency and not converted (ADR 0007 adds a converted balance next to them); unpriced positions are left out and counted.
- Badges: a radar signal or a negative material KAP disclosure not opened yet; `alerts-seen` sends back what was displayed,
  so something that arrives meanwhile stays new.

### Alerts
- In-app banner (React Query poll + focus refresh, last seen time in AsyncStorage). No new dependency.

## Consequences
- The average cost is not adjusted for splits; the user edits it (stated in the app).
- `X-Device-Id` is the only protection of a portfolio: authentication is required before a public release.
- Nothing is delivered while the app is closed: push and OS notifications need a development build (Phase 4C).
- News that the tagger links to the wrong single company can still become a catalyst.
- The scan runs in the API process; several workers would scan in parallel (the unique index keeps rows single).
