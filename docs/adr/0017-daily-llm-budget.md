# 0017 — Daily LLM budget

Date: 2026-11-25 · Status: accepted

## Context
ADR 0003 left one gap before a public address: many clients, or a loop in a background job, can spend without a limit. The per-job limits
(`RADAR_LLM_MAX_PER_RUN`, `MACRO_LLM_MAX_PER_DAY`, …) do not add up to a cost.

## Decision
- `llm/budget.py`: `BudgetedLLM` wraps the one LLM client in `main.py`, so every service is counted and limited. No service can bypass it.
- Two limits per Turkish calendar day: `LLM_DAILY_BUDGET_USD` (2.0) and `LLM_DAILY_MAX_CALLS` (600). 0 means no call. There is no value
  for "unlimited".
- Table `llm_usage` (migration `0011`), one row per day and model: calls, input, output, cache read and cache write tokens as billed, and
  the cost in micro-dollars. The cost is computed when the call ends, so a later price change does not rewrite old days.
- Prices are list prices in code. A model without a known price counts as dearer than every known one.
- A call reserves its worst case (nothing cached, longest answer) until its usage is known. Parallel calls cannot pass the limit together;
  the day can end above the limit by one call at most.
- What a call was billed for:
  - answered, also when the answer is unusable (schema, `max_tokens`, refusal): the reported tokens. The client therefore reads the raw
    response, because the SDK drops the usage when its own validation fails. With a server-side fallback every attempt counts
    (`usage.iterations`), each at the price of its model;
  - rejected (4xx, 429, 5xx) or not connected: one call, no cost;
  - timed out or cancelled: the reservation, because the answer may have been written.
- A used-up budget is `LLMError(reason="budget")`. `/analysis` answers with `mode = fallback`, `fallback_reason = budget_exhausted`,
  kept for `ANALYSIS_FALLBACK_CACHE_TTL_SECONDS` only.
- Background jobs ask `available()` first. Sentiment keeps its rules, KAP pages are not requested, radar, macro and digest use their
  templates. Nothing counts as a failed attempt, so waiting news, disclosures, macro and radar texts are done with the next budget. A
  digest is written once and keeps its template.
- A counter that cannot be read stops all calls. One that cannot be written keeps counting in memory and is written with the next call.
- `/health` has `llm_budget`: `date`, `used_usd`, `limit_usd`, `calls`, `max_calls`, `budget_exhausted`, `resets_at`.

## Why 600 calls
Measured on 2026-11-25 (04:30–07:58 UTC, one quiet morning): 55 Haiku calls for 0.025 USD and 2 reports for 0.042 USD, 14–19 background
calls per full hour. 150 calls would be used up around 10:00, when Borsa İstanbul opens, after less than a tenth of the cost limit. The
cost limit is the protection; the call limit stops loops.

## Limits
- Retries inside the SDK are one call here, and an attempt that timed out before a successful retry is not counted.
- Reports and background jobs share one budget: a day with unusually many news can use up what reports need.
- The figures are estimates from list prices, the invoice decides. Set a spend limit in the Anthropic console as well.
- `/health` is public: it shows the spending of the day to anyone who knows the address.
- One process. A second process sees saved usage, but not the running calls of the first.

## Rejected
- Counting in memory (a restart would reset the day), a limit per device (device ids can be invented), 429 for `/analysis`.
