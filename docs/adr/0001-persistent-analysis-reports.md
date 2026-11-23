# 0001 — Analysis reports are stored in the database

Date: 2026-11-23 · Status: accepted

## Context
`AnalysisReport`s lived in a per-process dictionary. A restart lost them (a new LLM call per symbol and empty
watchlist badges), and there was no history to calibrate scenario probabilities against (Faz 3).

## Decision
- Append every generated report to `analysis_reports` (migration `0003`): the full response as JSON `payload`, plus
  lookup/calibration columns. The in-memory cache is removed.
- `expires_at` (same TTL settings as before) decides whether a row is still served. Rows with another
  `scoring_version` or `disclaimer_version`, or a payload that no longer validates, are never served.
- `no_api_key` / `llm_disabled` reports are rebuilt as soon as the LLM is available.
- Database errors are logged and do not fail the analysis endpoint.
- Rows older than `ANALYSIS_RETENTION_DAYS` (365) are pruned daily.

## Consequences
One indexed query per analysis request and one per watchlist request. With several API processes, two of them may
build the same report at once (the lock is per process); both rows are kept and the newest is served.
