# 0016 — Weekly/daily alignment, chart structures and composite.v5

Date: 2026-11-25 · Status: accepted; the `bear_volatile` factor was removed the same day (see the amendment)

## Context
A report read single indicator values of one timeframe. It did not say that a rise runs against the weekly trend, that price and RSI
diverge, that the bands are tight or what price did at a level.

## Decision
### Timeframes (`domain/indicators/timeframes.py`)
- Weekly bars come from the daily bars already loaded (`W-FRI`), so stocks cost no request. Only finished weeks count: the running week
  would repaint. After a Friday holiday the week counts from the next session on.
- Weekly trend: close on the same side of the SMA50 as the slope of the EMA20 over 8 weeks; a flat slope (±1 %) counts when the close is
  more than 1 % beyond both averages on that side. With 28–49 weeks the EMA20 replaces the SMA50. A first version voted on EMA20 against
  SMA50; it called a stock 40 % below its weekly EMA20 sideways and was replaced for that reason. Its outcomes had been seen by then;
  the ranking of the five kinds was similar.
- Daily direction: close against SMA20 and change of the SMA20 over 5 sessions (band 0.25 ATR), RSI against 50 (±5); two of three.
- Five kinds: `aligned_bullish`, `aligned_bearish`, `counter_trend_bounce`, `pullback_in_uptrend`, `mixed`.
- Medium-horizon fund reports load the daily NAVs (one more TEFAS request per cached window). Stocks already did.
- Running session: VWAP distance and momentum only from minute bars a chart loaded in the last 15 minutes. Never a request of its own,
  never in a score; nothing when the market is closed and for funds.

### Structures (`domain/indicators/chart_structures.py`, daily, completed sessions)
- Divergence: pivots on closes (±3 bars, confirmed), both within 45 bars, ≥ 8 apart, newer one ≤ 12 bars old, price step ≥ 0.5 ATR,
  RSI step ≥ 3 points or MACD histogram step ≥ 0.05 ATR. Ends with a close beyond the pivot.
- Squeeze: bandwidth in the lowest 15 % of 120 sessions. Breakout: close outside the band within 5 bars of a squeeze, volume ≥ 1.3 ×
  SMA20, still outside.
- Levels: nearest 20/60 session extreme before the last 3 sessions, EMA200, SMA50: `support_retest`, `support_breakdown`,
  `resistance_breakout`, `resistance_rejection`; volume confirmation is stated, not required.
- Funds: alignment and close-based divergence only.

### Score
- `SCORING_VERSION = composite.v5`. A **positive** C is multiplied by 0.5 in a `counter_trend_bounce` and by 0.75 in `bear_volatile`
  (0.5 for an oversold reversal, as before). The strongest one applies, they do not stack. Nothing is scaled up.
- Structures and the other alignments have no effect. T is unchanged, so the radar's matches and `radar.v2` are too.

### Narrative
- `analysis.v4`, `radar.v3`: structured `timeframe_alignment` and `chart_structures` plus their sentences from code.
- New guard: a text may name a divergence (with its sign), a squeeze or a counter-trend bounce only if the input has it.

### Storage
- No migration: the report is a JSON payload, radar facts are part of `summary_context`.

## Measured
16 assets, `docs/backtest/2026-11-25-composite.v5.md` (bars until 2026-11-25; windows overlap, so n is not the number of independent
observations).

| | v4 | v5 |
| --- | --- | --- |
| short, test ≥ 2022: log-loss | 1.08898 | 1.08895 |
| short, training: log-loss | 1.07819 | 1.07842 |
| medium, test ≥ 2020: log-loss | 1.07603 | 1.07611 |
| medium, training: log-loss | 1.08486 | 1.08513 |
| short, test: direction hits | 0.523 | 0.523 |
| medium, test: direction hits | 0.598 | 0.598 |

- **v5 is not better than v4.** The log-loss is 0.0002–0.0003 worse in both training periods, 0.00008 worse in the medium test period
  and 0.00003 better in the short one. Direction hits do not change.
- The factors 0.5 and 0.75 are round, conservative numbers, not fitted. They were chosen after the training and the test tables of an
  earlier run had been seen, so the test period is not untouched evidence for them.
- `counter_trend_bounce` has the lowest frequency of rises of all alignments in every horizon (short 5 days 0.303 against 0.327–0.352,
  medium 13 weeks 0.376 against 0.438–0.452). This supports not adding optimism there. In the short test period the damping lowers the
  log-loss of these rows (1.07959 → 1.07914); in training it raises it, because the sample's drift rewards any bullish claim.
- `bear_volatile` with C > 0: the damping **raises** the log-loss in all four subsets (short test 1.08377 → 1.08403, medium test 1.09630
  → 1.09759). The data do not support it. It is kept as a requested protection: it only lowers the claimed rise by about half a point to
  a point of probability. It is the first candidate for removal.
- Aligned trends and structures add no usable direction: rank IC −0.07 … +0.08 without a stable sign, and breakouts downwards were
  followed by rises more often than average. Hence no weight.

## Limits
- Survivors only, a rising sample, no news history. The thresholds of the structures are conventional values, not fitted.
- The subset hit rates of v4 and v5 cover different rows (|C| > 0.2), so they are not directly comparable.
- Pivots need three more bars: a divergence is seen late by design.
- The narrative guard covers divergence, squeeze and bounce by name. Breakouts and level tests are covered by the prompt and by the
  number guard only.

## Amendment (2026-11-25): composite.v5.1
- The `bear_volatile` factor 0.75 is removed: the data did not support it in any subset. The factor 0.5 for a `counter_trend_bounce` stays.
  An oversold reversal in `bear_volatile` keeps the 0.5 it has had since v3. A changed constant needs a new version, and reports written
  with the 0.75 carry `composite.v5`; hence v5.1 instead of a silent v5.
- Measured again (`docs/backtest/2026-11-25-composite.v5.1.md`, newer data end, so v4 differs slightly from the table above):

| log-loss | v4 | v5.1 | difference (v5 in the first run) |
| --- | --- | --- | --- |
| short, training | 1.07819 | 1.07831 | +0.00012 (+0.00023) |
| short, test ≥ 2022 | 1.08900 | 1.08898 | −0.00002 (−0.00003) |
| medium, training | 1.08486 | 1.08487 | +0.00001 (+0.00027) |
| medium, test ≥ 2020 | 1.07597 | 1.07598 | +0.00001 (+0.00008) |

- v5.1 costs less than v5, but it is still **not better than v4**. Direction hits are unchanged (0.523 / 0.598 in the test periods). The
  removal was decided on the results of the same periods, so this is no independent confirmation.
- Sessions: prices of single stocks can arrive a session later than the index. The comparison with the index in a report now states its
  closing date, a macro bullet with an index percentage must carry its session (guard, `macro.v2`), the narrative prompt asks for dates
  (`analysis.v5`), and when both parts end on different sessions code adds one sentence with both dates to `rationale`
  (`macro.index_session` is new in the API). That the model writes the date into every sentence of its own is asked for, not enforced.

## Rejected
- Weekly bars from the provider (more quota), a repainting running week, weights for structures, upward factors for aligned trends.
