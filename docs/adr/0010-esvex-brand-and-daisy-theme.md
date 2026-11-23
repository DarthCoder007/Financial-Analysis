# 0010 — Esvex brand and the daisy theme

Date: 2026-11-23 · Status: accepted

## Context
The app is published as **Esvex** by ShevoDesign. The existing themes had to stay exactly as they are, with one more, decorated
theme beside them.

## Decision
### Identity
- Name `Esvex`, Android package and iOS bundle `com.shevodesign.esvex`, URL scheme `esvex`.
- **A new package is a new app for Android**: it does not update `com.financeapp.radar` and does not see its data (device id,
  watchlist, portfolio, alerts, settings). Move with the backup (Ayarlar → Yedekleme) and remove the old app. EAS creates a
  new signing key for the package.
- The EAS `slug` (`finance-app`) stays: it is bound to the EAS project and is not visible. The backup format
  `finance-app-backup` and the storage keys `finance.*` stay too, so that older backups can be restored.

### Images (`mobile/assets/`, made from `logo.png`)
- The logo's white letters and leaf tip are transparent in the file; they are white again inside the disc.
- Adaptive icon: the round logo is 612 of 1024 px, inside the 66/108 circle that no launcher cuts, on `#0F1115`.
- Splash: Android draws a 288 dp canvas and only shows its 192 dp circle, so logo and "Esvex · by ShevoDesign" are one image of
  192 dp (largest radius 87 dp). It is dark in every theme: the splash screen is drawn before the settings are read.
- Notification and themed (monochrome) icons are the leaf's silhouette; Android only uses their alpha.

### Theme "Toz Pembe · Papatya"
- A third `ThemeName` (`daisy`) beside `dark` and `light`; `mode` stays `light` for the status bar and navigation. It is only
  chosen by hand, never by "Sistem".
- New tokens `accent`, `onAccent` and `selected` carry the rose-gold; in dark and light they equal the colours used before, so
  those themes do not change. The direction palettes keep their marks; only their text steps are darker on pink.
- Decoration (`components/Botanical.tsx`) is drawn from `botanical` tokens and renders nothing when they are null. It lies
  behind the content, takes no touches and is hidden from screen readers. Text over its strongest colour keeps 4.5:1.

## Consequences
- Both apps can be installed at once; both would then notify until the old one is removed.
- Every new surface needs a value for three themes.
