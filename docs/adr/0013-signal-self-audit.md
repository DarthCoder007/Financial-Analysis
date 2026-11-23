# 0013 — Self-audit of past signals (`audit.v1`)

Date: 2026-11-24 · Status: accepted

## Context
The app describes setups and scenarios, but nobody checked what happened afterwards. ADR 0002 found no proven directional
information in the technical score, so an honest record matters more than a flattering one.

## Decision
### Rules (`app/audit/rules.py`, pure)
- Horizons: 5 and 10 trading days, counted by the bars of the asset itself (holidays and halts are not days).
- **Reference close**: the session in progress when the signal appeared, outside trading hours the last completed one. The price
  at the moment of the signal is not stored and could not be compared with history adjusted for later splits and dividends.
- **Radar signal**: hit when the close moved in the direction of the signal. Neutral catalysts make no claim and are not audited.
- **Report**: hit when the dominant scenario happened. `base` = the log return stayed within ±0.5 σ √h (σ of the 60 sessions
  before): the classes of the backtest. Only short-horizon reports, the first per asset and session (they are rewritten every 30
  minutes and would count the same claim many times).
- Both closes are read together, from the same adjusted series, and stored with `AUDIT_VERSION`; an outcome is never recomputed.
- Regime of a radar signal: the benchmark on the last session completed at that time; reports keep the one they were written
  with. Funds and missing data form the group `unknown`.
- A radar row is reused when a setup reappears, therefore the key is source + id + horizon + time of the signal, and
  `radar_signals.detected_setups` keeps what was seen at detection.

### Job
`signal_audit`, daily at 01:15 Europe/Istanbul (after both markets), and once 150 s after start for servers that are off at night.
Idempotent; only symbols with a due outcome are loaded, with the quota-free providers. A signal without a price is given up after
120 days.

### `GET /radar/performance`
Hit rate and mean return per horizon, by setup and by regime; reports by scenario and by regime; pending counts and the earliest
date of the next result. Groups with fewer than 20 samples have `sufficient = false`, and the app shows their count instead of a
percentage. `disclaimer` is mandatory.

### Mobile
A collapsible "Sinyal Karnesi" above the radar list. Before the first result it says what is being waited for and until when.
The rate itself is never green or red, which would read as a verdict; only the mean return has a direction colour and a sign.

## Consequences
Samples overlap (many signals share the same market days), so a rate is a record and not evidence of skill. The audit changes no
score, weight or order. It must not be used to tune rules without a backtest.
