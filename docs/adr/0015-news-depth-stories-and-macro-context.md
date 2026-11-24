# 0015 — KAP attachments, company matching, 72-hour stories and macro context

Date: 2026-11-25 · Status: accepted

## Context
Many KAP disclosures say "see attachment". Only followed stocks were read. Titles of most BIST companies were not recognised in news.
Copies of one report counted as separate evidence. A report could not tell a market-wide move from a company event.

## Decision
### KAP attachments
- `news/attachments.py` + `pypdf` (pure Python, no system library; text only, no tables, no OCR). KAP serves a PDF wrapped in a
  serialized Java `byte[]`; the wrapper is removed by its fixed header and length, nothing is deserialized.
- Read when the page text is short (< 400 characters) or the subject is critical. Not when the page has the structured income
  statement (XBRL): the PDF repeats it less reliably.
- KAP's own host only, no redirects, streamed, ≤ 5 MB, first 4 pages, 5000 characters, 20 s, shared `Pacer`.
  Any failure keeps the text of the page and then the title: `attachment_status` = `read`, `no_text`, `too_large`, `failed`, `quota`.
- Text and result are stored per disclosure (`kap_details`, migration `0010`): one download and one extraction. Prompt `kap.v2`.
  Numbers must be in the page or the PDF word for word.
- The scheduler reads followed stocks first, then material disclosures of BIST 30 and of stocks with an open high-priority signal.
  Quotas (counted in the database): 60 pages per hour and 400 per day, 20 PDFs per hour and 120 per day.

### Company matching
- The whole KAP directory feeds the tagger. Title roots are weak aliases: one company only, not an everyday word, place, trade or
  foreign group (`news/company_context.py`), written with a capital, a business word within 8 words, and not a group ("X ailesi") or
  the employer of a quoted analyst. Curated brands and full names keep their rules.
- Texts about sports without finance wording tag only the listed clubs.

### Stories and news flow
- `news/stories.py` (pure): material items of one asset are grouped by shared title stems (≥ 60 % of the shorter title, ≥ 3) within
  72 hours, or by the same topic for a disclosure and a report within 24 hours. Titles with different figures stay apart.
- **Scoring:** a story is one observation (weighted mean score, weight of its strongest item). This changes the formula:
  `SCORING_VERSION = composite.v4`. Coefficients are unchanged.
- `news_momentum` = shrunk weighted direction of the stories × min(streak, 3) / 3. A follow-up of an old story does not prolong the
  streak. It is shown and given to the narrative as a fact; it is **not** in any score (unmeasured, ADR 0002).
- Radar: a card lists one item per story. What matches and its priority are unchanged, so `RULES_VERSION` stays `radar.v2`.

### Macro context
- `macro/`: BIST 100 and S&P 500 (SPY) sessions and TCMB USD/TRY as sentences from code, headlines of trusted feeds about TCMB/Fed rate
  decisions and TÜİK inflation by keyword, two Haiku bullets (`macro.v1`), template otherwise. One row per day (`macro_digests`),
  rewritten only when the inputs change, at most 6 LLM calls a day.
- Guard per bullet: numbers only next to the name of their source, direction of a percentage, no prediction, no advice.
- `analysis.v3` gets it as `<macro>`; it may not be given as the cause of a company's move. American assets get the American part.
  It changes no number. No endpoint of its own.

## Measured (development database, 2026-11-25)
- 4 live disclosures with a PDF: 3 read, 1 scan (`no_text`).
- 545 material (asset, item) pairs → 434 stories. Copies and KAP + report pairs merge.
- 1904 stored articles: 2 new correct tags, the known sponsor tags (TCELL, TURSG) removed, no false positive found by hand. The gain
  is small because most articles are not about a small company; the rule prefers missing a tag to a wrong one.

## Limits
- Scanned PDFs, Excel attachments and later PDFs of a disclosure are not read. Disclosures extracted before are not read again.
- A Turkish and an English report of one event are two stories. A mega event (Nvidia's CEO, 173 items) still splits into 128.
- The macro part sees what feeds report; there is no official calendar, so a decision without a headline is missing.
- The effect of stories on the quality of the news score is unmeasured: no history of scored news yet.

## Rejected
- `pdfplumber` (tables, but heavier and slower), OCR, the KAP PDF endpoint of the disclosure itself (repeats the page).
- Embeddings for clustering: not deterministic across versions, and another paid provider.
- Momentum in the composite score: no evidence.
