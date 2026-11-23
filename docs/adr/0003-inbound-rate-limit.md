# 0003 — Inbound rate limiting in process

Date: 2026-11-23 · Status: accepted

## Context
The API has no authentication and one endpoint can trigger paid LLM calls. Nothing limited a single client.

## Decision
- A token bucket per client address in `core/rate_limit.py`: `RATE_LIMIT_PER_MINUTE` (300; a full watchlist opens about
  one request per row) and a stricter `RATE_LIMIT_ANALYSIS_PER_MINUTE` (20) for `/assets/{symbol}/analysis`.
- 429 `TOO_MANY_REQUESTS` (distinct from the provider's `RATE_LIMITED`) with the standard envelope and
  `Retry-After`. The general limit is middleware (`/health` exempt); stricter limits are route dependencies.
- The key is the socket peer (IPv6 by /64). `X-Forwarded-For` is ignored here because clients can forge it; behind a
  proxy run uvicorn with `--proxy-headers --forwarded-allow-ips`.
- Buckets live in an LRU of 10 000 clients. No new dependency.

## Consequences
With several API processes each has its own buckets. A distributed client can still spend LLM budget: before a public
release add authentication and a global daily LLM budget, plus a request body limit at the proxy.
