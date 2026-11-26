# 0023 — Turkish and English

Date: 2026-11-26 · Status: accepted

## Context
Phase 6 of v2 opens the app to a wider test group, some of whom do not read Turkish. Every screen, the texts the server
writes (trend sentences, the invalidation sentence, fact lines, disclaimers) and the two texts a model writes on request (the
analysis report and the watchlist daily summary) must be available in English. The rules stay the same in both languages:
numbers come from code, text from the model, no advice.

## Decision
### Mobile (`src/i18n/index.ts`)
- No i18n library and no key files: every text sits next to its code as a pair, `tx('Takip', 'Watchlist')`, and lookup
  tables use `localized({ tr, en })` with the same keys. A missing half is a type error, so a translation cannot go
  missing or drift away from its sentence. Lists built at module level became functions (`RANGES()`, `PERIODS()`), so they
  are read in the current language.
- Default: Turkish when the device language is Turkish, otherwise English. Settings → "Dil · Language" stores the choice
  (`finance.lang.v1`). Changing it re-mounts the app (the root is keyed by the language) and drops the cached queries.
- Number formats follow the language: `1.250,50 ₺` / `₺1,250.50`, `%4,2` / `4.2%`, `Mr` / `B`, `20.11.2026` / `20 Nov 2026`.
  A date typed in a form is always `dd.mm.yyyy` (`editableDay`), which `parseDay` reads back in both languages.
- The guide (Academy) has a full English copy (`content/academy.en.ts`) with the same ids and answers.
- Every request sends `Accept-Language: tr|en`.

### Backend (`app/core/language.py`)
- A middleware reads `Accept-Language` (the first `tr*` or `en*` tag, Turkish otherwise) into a context variable and answers
  with `Content-Language` and `Vary: Accept-Language`. Deterministic text reads it through `pick(tr, en)`, so no language
  parameter is threaded through the calls. Jobs, tests and old clients get Turkish.
- Number helpers (`analysis/facts.py`: `fnum`, `fpct`, `fday`) follow the language too, and so do the guards: they already
  read both number styles; English prediction wording and English chart structure names were added.
- **Caches carry both languages** where one load serves every reader: directory sentences and the rate list are built once
  per language (`Localized`, `both()`), so one provider call still feeds both.
- **Analysis reports are stored per language:** `analysis_reports.lang` (migration `0013`, existing rows are `tr`), the lookup
  and the build lock include it. An English report is built only when an English reader asks for one; its prompt is
  `analysis.v5.en` (the same rules, English wording and examples) and its version is stored with it. The numbers are the same
  in both reports because the scoring does not depend on the language. The signal audit takes the first report per session,
  so two languages are not counted twice.
- **Watchlist summary:** the cache key starts with the language; English uses `watchlist_summary.v1.en`; the template and the
  fixed messages have English versions.
- **Shared stored text stays Turkish:** the radar summaries, the morning digest and the macro agenda are written by jobs for
  everyone. Their builders run under `@turkish`, so a request in English that triggers a macro refresh cannot store a
  Turkish sentence with English number formats.
- Error envelopes keep English technical messages; the app shows its own text by error code.

## Consequences
- A reader of each language costs one report model call per symbol and horizon while the report is valid; with few English
  readers this is a small part of the daily budget (ADR 0017).
- English screens still show Turkish where the data is Turkish: news headlines, KAP disclosures and their summaries, radar
  summaries, the morning digest, macro bullets, company and fund names. Translating them would need another model call per
  item, which was not done.
- New user-facing text must be written as a pair; the type checker enforces it on the mobile side, `pick` on the server side.
