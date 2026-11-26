# 0021 — Financial literacy guide, floating tab bar, motion and three new themes

Date: 2026-11-26 · Status: accepted

## Context
Phase 4 of v2 closes the plan with a guide for people who know nothing about markets, a more modern bottom navigation, visible
feedback on touch, and three more themes. Two rules shape it: no extra model cost and no advice.

## Decision
### Guide ("Eğitim")
- Fixed Turkish text in `src/content/academy.ts`, shown by `app/academy.tsx`, opened from a highlighted card under the categories
  of the market drawer. No model writes or changes it, so it costs nothing and cannot drift into advice.
- Five tracks (stocks, funds, currency and inflation, leverage, Esvex indicators). Each has short lessons that open one at a time
  (terms, one worked example, where it is in the app) and one self-check question with the reason after a choice. A fixed
  "Eğitim amaçlıdır" notice closes the page.
- Explanations of Esvex's own labels follow the backend rules (`analysis/status.py`, the regime rules, `invalidation.py`). They must
  be changed together when a rule changes. Examples use round illustrative numbers, never market data.

### Themes
- `cyberpunk` (#090A14, cyan #00F5D4, magenta #FF2A85, card corner 6), `midnight` (#0B111E, champagne gold #E5B84B) and `nordic`
  (#0F172A, ice blue #38BDF8) are dark themes. "Sistem" still chooses only between Koyu and Açık.
- New tokens: `accentAlt` (small highlights, never a price direction), `accentSoft` (derived) and `cardRadius`. Muted text was raised
  until every text token is at least 4.5:1 on every surface of its theme.
- Controls that mark a choice or progress use `accent`: primary buttons, selected filter chips, the selected segment label, the
  active tab, loading lines and spinners, pull-to-refresh, floating buttons. In Koyu and Açık `accent` equals the text colour,
  so those themes look as before. The app has no `Switch`; choices are radio rows whose check mark uses `accent`.

### Navigation and motion
- `FloatingTabBar` replaces the default bar: a rounded, lightly shadowed pill with a sliding accent pill behind the active tab.
  It takes its own height in the layout instead of floating over the screens, so no list scrolls under it and no screen needed
  extra padding. Tabs shift sideways when switching.
- `PressScale` springs buttons, chips, tabs and drawer rows to 92–98 % while pressed. Drawer rows slide in one after another. A theme
  change fades the old background away (`ThemeFade`, 360 ms). Everything is skipped when the device asks to reduce motion.
- The radar banner floats over the bottom of the screens and covered the "AI Haber Özeti" button. It now writes its height to a
  tiny store (`lib/overlay.ts`). The button springs up above it, and the watchlist adds the same height to its bottom padding.

## Consequences
- No backend change and no new model call.
- Checked on the web at 320 and 390 px in all six themes (home, guide, settings, news): no horizontal overflow, no console errors.
  The banner and the button were checked together with a radar response faked in the browser. Not tried on a physical phone.
- On the web, a theme change re-renders the whole app, so the fade pauses for a moment; on phones the fade runs on the native
  driver.
