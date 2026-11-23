# 0006 — Standalone APK, server address setting and local notifications

Date: 2026-11-23 · Status: accepted

## Context
The app only ran inside Expo Go, where the backend address comes from Metro and background work is not available. Phase 4C
needs an installable APK that talks to a backend on the same Wi-Fi and real notifications for the user's own assets.

## Decision
### Server address
- The address is stored on the device (AsyncStorage `finance.server.v1`) and edited in the "Sunucu Bağlantısı" modal,
  which tests it with `/api/v1/health`. Order: stored > `EXPO_PUBLIC_API_URL` > Metro's LAN host > `extra.defaultApiUrl` of
  `app.json` > localhost.
- `fetchClient` is a proxy that looks up the client of the current address on every call; changing the address resets all
  queries, so nothing of the old server stays on screen.
- `usesCleartextTraffic` is on: Android blocks plain HTTP in release builds and a LAN backend has no certificate. It must be
  removed, and HTTPS used, before any public release.

### Notifications
- **Local, not push.** Push needs FCM credentials, a token registry and a public backend; a LAN backend cannot use it.
- `GET /alerts` (device header) returns high-priority radar signals and negative material KAP disclosures of the last 24
  hours for followed and held assets, with a stable `id`. The server keeps no delivery state; the app keeps the ids it has
  shown (last 300).
- Checks: every 5 minutes and on focus while open (React Query); about every 15 minutes in the background
  (`expo-background-task` / WorkManager, minimum interval, inexact, needs a network).
- The task is defined before the router loads (`mobile/index.ts`), because a background start has no screens.
- Texts are descriptive ("Düşüş Riski", trigger names) and carry a short disclaimer. Lock screen: private visibility, so it
  does not reveal what the user holds. More than three new alerts become one summary.
- Permission is asked once, after the user follows or holds something; a switch in the settings turns it off.
- `allowBackup` is off: the device id identifies watchlist and portfolio.

### New dependencies
`expo-notifications`, `expo-background-task`, `expo-task-manager` (peer of the former), `expo-build-properties`.
`eas-cli` is a global tool, never a project dependency.

## Consequences
- No alert arrives while the phone cannot reach the backend (other network, computer off); it is shown at the next check if
  it is at most 24 hours old.
- Expo Go: local notifications only while the app is open; no background task.
- A new install has a new device id, so its watchlist and portfolio start empty.
- `expo prebuild` on Windows can hang in a package rename step (a glob with backslashes walks the working directory); run
  it from an empty directory or build on EAS.
