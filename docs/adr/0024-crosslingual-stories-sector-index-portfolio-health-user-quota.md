# 0024 — Cross-lingual stories, sector index, portfolio health and a daily AI limit per user

Date: 2026-11-26 · Status: accepted

## Context
Phase 7 of v2 follows the Turkish/English work (ADR 0023) and the wider test group it opens the app to. Four gaps showed up:
global stocks get the same event from Turkish and English sources, which the title-stem rule of ADR 0015 cannot join, so one
event counted twice in the news score and the story count; a BIST stock was compared only with BIST 100, which hides whether
it moves with its own sector; the portfolio showed profit and loss but nothing about how the money is spread; and with more
testers one person could use up the shared daily AI budget (ADR 0017) for everyone. The rules stay: numbers from code, text
from the model, no advice, both languages.

## Decision
### Cross-lingual clustering (`news/crosslingual.py`, `news/stories.py`)
- Two items of the same asset in different languages (`news_items.language`, both known) join one story only within 24 hours
  (`REPORT_WINDOW`) and only by `same_event`; items of one language keep the old rule (72 hours, title stems).
- `same_event` compares features drawn by code: canonical financial terms (a table of Turkish and English stems per term:
  `earnings`, `guidance`, `downgrade`, `buyback`, `lawsuit`, `export_curb` …; stems of three letters or fewer match whole
  words only), figures (`%5,2` and `5.2%` are both `pct:5.2`; `1,27 milyar` and `1.27 billion` are both `num:1.27e+09`;
  the separators follow the item's language) and names (capitalised words outside a stop list, the asset's own name left out).
- Conflicting figures keep two items apart (a different amount is a different event, as in ADR 0015). A shared figure needs
  one more piece of evidence; without figures, two shared terms or names are needed.
- Deterministic, no model call. The news score and `news_momentum` already count one observation per story, so the change
  reaches them without a scoring change.

### BIST sector index (`domain/bist_sectors.py`, `analysis/context.py`)
- The sector comes from the "Sektör" column of İş Yatırım's company page, which the fundamentals call already reads
  (`CompanyRatios.sector`, `Fundamentals.sector`). A table maps its 53 sector names to a chain of indices: the specific one
  first, then its main group (`Bankacılık → XBANK, XUMAL`; `Havayolları ve Hizm. → XULAS, XUHIZ`; `Savunma → XUTEK`).
  Health, media and "other" have no index and stay on BIST 100 only.
- `RegimeService.index()` loads an index like the regime benchmark but never raises; `_sector()` tries the chain and takes
  the first index with enough closes for `relative_strength`. An index Yahoo cannot serve is skipped silently, and the
  BIST 100 comparison and the report do not depend on it.
- `ScoringFactors.sector_relative_strength` (5 and 20 day returns and gaps, the index, the sector name), a fact line and
  `sector_index` in the computed block. **Context only:** it does not enter the score (`composite.v5.1` unchanged). The
  prompt became `analysis.v6` / `analysis.v6.en`: one rationale bullet may say whether the stock moves with its sector.
- Mobile: a "Sektör kıyası / Sector comparison" row in the "Scores / technical detail" panel, under relative strength.

### Portfolio health (`portfolio/health.py`, `GET /api/v1/portfolio/health`)
- Computed from the same prices and TCMB rate as the portfolio, no model call: market weights (BIST, US, TEFAS), TL vs
  foreign currency (US stocks in USD, funds by their published allocation: foreign equities and foreign debt), the largest
  asset, the top three, HHI and effective positions (1 / HHI) with a level (high below 3, moderate below 6), and warnings:
  one asset above 35 %, one market above 85 %, one currency above 90 %, fewer than 3 priced positions.
- The app has no FX positions of its own, so "FX" is expressed as currency exposure rather than as a market.
- Three summary sentences written by code in the request language; the fund allocation lookup runs under an 8 s budget and
  an unknown allocation counts as TL (`funds_unknown`). With USD positions and no rate the status is `unavailable`.
- Mobile: a collapsible "Portföy Sağlığı / Portfolio Health" card under the profit/loss card (theme share colours, warning
  colours, all seven themes).

### Daily AI limit per user (`llm/budget.py`, `LLM_PER_USER_DAILY_LIMIT=12`)
- `UserQuota` counts new AI generations per account or device per Turkish calendar day in `llm_user_usage` (migration
  `0014`; rows older than 7 days are pruned). 0 means no personal limit.
- A request that may generate (an analysis report or a watchlist daily summary that is not stored yet) runs in a
  `quota_scope(owner)`; the owner is the account, else `X-Device-Id`, else the client address. The first model call of the
  scope takes one unit; later calls of the same generation are free. Stored reports and summaries, charts, the directory
  and the radar never open a scope and stay unlimited; jobs have no scope.
- Without a unit `BudgetedLLM` raises `LLMError(reason="budget")`, so every caller takes its existing deterministic path,
  and `quota_blocked()` lets it report `fallback_reason="user_quota"`. Such a report or summary is **not stored**: those
  caches are shared, and another tester with units left should get the model's text.
- Mobile: the analysis request sends `X-Device-Id`; a `user_quota` report shows "Günlük kişisel AI analiz limitinize
  ulaştınız; deterministik teknik özet gösteriliyor" (and its English pair).

## Consequences
- Yahoo has daily history only for XU100, XBANK and XUSIN among BIST indices; the other indices return the last session
  only. Today only banks and industrial companies get a sector comparison. EODHD (no key) or a paid Twelve Data plan would
  cover the rest without a code change.
- The cross-lingual rule can join two reports of one ongoing story (on real data an S&P and a Moody's note joined through a
  shared name within 24 hours); this is accepted as one story. It was checked on stored NVDA news, not measured.
- A refused generation is rebuilt on the next request after the limit resets; with a limit of 12 a tester can open about
  twelve new reports or summaries a day. Stored ones are free, so the cost to the shared budget is bounded by
  testers × 12 calls at most.
- The sector comparison and the portfolio health describe; they do not advise and do not change any score.
