# 0011 — composite.v3: market regime, relative strength, volume, KAP bodies and invalidation

Date: 2026-11-23 · Status: accepted

## Context
composite.v2 looked at one chart and its headlines only. A report should also know the state of the market, whether a move was
traded, what the company is valued at and what an important disclosure actually says. ADR 0002 still holds: the technical score
has no proven directional information.

## Decision
### Market regime (`app/regime/`)
- Benchmarks: BIST → `BIST:XU100`; NASDAQ/NYSE → `NYSE:SPY` (stands for the S&P 500; the app has no symbol for `^GSPC`, and SPY
  is served by every US provider). TEFAS has none.
- Rules on completed sessions, in this order: `bear_volatile` = close < SMA50 < EMA200 with a negative 20 session return, or
  ATR% in the top tenth of its last year with a 20 session return of −3% or worse; `bull` = close > SMA50 > EMA200 with a
  positive 20 session return; otherwise `sideways`. Too little history → no regime.
- Computed once per session and cached. On failure the last one is served for at most 12 days, then the layer is skipped.
- In `bear_volatile`: uncertainty +0.15; only half of an oversold signal counts in the technical score, and a positive composite
  score that rests on one is halved; the first risk names the market pressure (also in reports written by the LLM).

### Layers (`analysis/factors.py`)
- **Relative strength** (±0.10): 5 and 20 session return minus the benchmark's. It only acts on divergence, as requested: ahead
  of a falling index, behind a rising one. The benchmark itself and funds have none.
- **Volume**: last completed session / SMA20(volume). ≥ 1.5 in the direction of the score ×1.10; < 0.75 ×0.90 and marked as weak
  confirmation; high volume against the score neither helps nor hurts.
- **Valuation** (composite term, ±0.02 short, ±0.05 medium): P/E and P/B of BIST companies against fixed neutral values (12 and
  2); a loss or negative equity counts as weak. Fixed values know no sector, so the weight is small and no text calls a share
  cheap or expensive.
- A missing input makes its layer `null`/neutral; the report is still served. Scenario parameters are those of v2.

### Invalidation
The level belongs to the more probable of the bullish and bearish scenarios ("Dengeli" has no direction): 0.25 ATR(14) beyond the
nearest support/resistance that is 0.5–3 ATR away, otherwise 2 ATR from the last close. Decimals follow the app's price rule
(2; 4 below 1,00; funds 6). It describes when the scenario no longer holds; it is not a stop-loss or a target.

### KAP bodies (`news/kap_detail.py`, table `kap_details`, migration `0007`)
- Pages of high and medium disclosures are read for followed or held BIST stocks (scheduler) and, at most 4, before an analysis.
  Requests use the existing KAP pacing and our own generic User-Agent. KAP publishes no rules for robots (that path returns its
  error page), pages answer normally, and nothing is done to get around a block.
- Each page is fetched once; the body (max. 6000 characters; financial reports: revenue and profit lines only) is stored. Three
  failed attempts → title only. Without an LLM no page is fetched. Circuit-breaker, SPK ban, warrant and declaration notices
  are not read.
- Haiku (`kap.v1`, at most 4 disclosures per call, once per disclosure) returns `catalyst_type` and `impact_summary`. Guards: one
  sentence, every number verbatim in the body, no advice, no forecast. A violation, or a page that only refers to an attachment
  → `impact_summary = null` and the title is shown.
- Attachments (PDF) are not read.

### Radar (`radar.v2`)
The technical score has the v3 layers. A breakout or crossover confirmed by volume is medium priority on its own; in
`bear_volatile` an oversold reversal no longer raises the priority. Catalysts carry type and impact; text that arrives later
updates the open signal without alerting again.

`kap_impact` (read time, not stored): the sentence of the disclosure behind the signal, otherwise the newest one of a followed or
held asset from the last two weeks, also on purely technical signals. The card shows it apart from the reason, with type and age.

## Measured (`docs/backtest/2026-11-23-composite.v3.md`)
Relative strength, volume and regime were applied as in production; news and valuation have no history and are unmeasured.

| | rank IC v2 → v3 | log-loss v2 → v3 (test period) |
| --- | --- | --- |
| short | 0.0071 → 0.0058 (5 d), 0.0113 → 0.0099 (10 d) | 1.0887 → 1.0890 |
| medium | 0.0079 → 0.0029 (4 w), 0.0150 → 0.0125 (13 w) | 1.0751 → 1.0758 |

- **v3 is not better than v2; it is marginally worse.** The differences are small, but none points the right way.
- In `bear_volatile` the score's hit rate is 0.47 (short) and 0.49/0.47 (medium): it is worse than a coin there, and rises were
  no rarer than in other regimes. This supports doubting the score in that regime; it does not support expecting falls. The
  damping of oversold signals is the requested caution, not a measured improvement.
- A session of ≥ 1.5 times the volume in the score's direction has no higher hit rate than a normal one (0.519 / 0.522).

The layers are therefore context and are capped. Reports still say "Dengeli" and "Düşük güven" almost always (pinned by tests).

## Consequences
- Stored v2 reports are not served any more. Contract additions only (v1).
- More requests: two index series per session, one KAP page per important disclosure of followed stocks.
- Widening a layer, or presenting one as a signal, needs a new backtest. The comparison of past signals with what happened (self
  audit) is deliberately left for the server stage.
