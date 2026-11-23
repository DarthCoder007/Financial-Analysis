# 0002 — composite.v2: scenario probabilities calibrated by backtest

Date: 2026-11-23 · Status: accepted · Data: [backtest report](../backtest/2026-11-23-composite.v2.md)

## Context
The v1 scenario formula (softmax with gain 2.4) was never checked against prices. A walk-forward backtest of 16 assets
(8 BIST, 8 US; daily 2015–2026 at 5 and 10 trading days, weekly at 4 and 13 weeks) scored every bar with the production
`technical_score`, using only data available on that bar.

## Findings
- v1 is heavily overconfident in both directions. 5 days after a score above 0.6 it predicted 68% bullish; 35% happened.
  After a score below −0.6 it predicted 66% bearish; 26% happened. Out-of-sample log-loss 1.33 (short) and 1.30 (medium)
  is worse than answering 1/3 for everything (1.10).
- The technical score has almost no directional information: rank IC +0.007 (5 days) and +0.011 (10 days), BIST slightly
  positive, US slightly negative, signs change between sub-periods.
- The fitted gain (0.20 short, 0.32 medium) partly absorbs the sample's upward drift, because scores are positive on
  average. With drift as a separate parameter it is 0.044 and −0.016.

## Decision
- Keep T, S and C unchanged; re-weighting the technical components did not help out of sample.
- Per-horizon `ScenarioParams` from the training period only: short `gain 0.20, base 0.38, U +0.07`, medium
  `gain 0.32, base 0.28, U 0` (the negative fitted U was not used).
- No bullish intercept, although it would score better: drift of surviving large caps is not a forecast for an asset.
- `confidence` is the probability of the dominant scenario (≥0.55 high, ≥0.45 medium), not the size of the score.
- Horizons are described as the tested ones: short ≈1–2 weeks, medium ≈1–3 months.

## Consequences
- The dominant scenario is "base" and confidence "low" in practically every report. That is what the data supports; tests
  pin it, so stronger claims need a new backtest. Trend and momentum labels still describe the current picture.
- Out-of-sample log-loss: short 1.335 → 1.089, medium 1.297 → 1.075 (1/3 for everything: 1.099).
- Not measured: the news score (no history; only stored reports from now on allow it), transaction costs, TEFAS funds.
  Overlapping windows and correlated assets make the sample much smaller than its row count.
