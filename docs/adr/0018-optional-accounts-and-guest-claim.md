# 0018 — Optional accounts and guest data claim

Date: 2026-11-25 · Status: accepted

## Context
Every personal list belonged to a device id. A lost phone meant lost data, and a list could not be used on two phones. An account must
stay optional: a guest keeps all features.

## Decision
### Owner of a row
- `watchlist_items`, `portfolio_positions`, `portfolio_transactions`, `price_alerts` and `morning_digests` get a nullable `user_id`
  (migration `0012`). The row's `device_id` holds the owner key: the device id of a guest, `user:<id>` of an account
  (`domain/owners.py`). A header can never contain a colon, so no client can pass an account's key as a device id. All unique constraints,
  queries and limits work unchanged for both kinds of owner; `user_id` is derived from the key when a row is written.
- A valid `Authorization: Bearer` decides the owner. An invalid or expired one is 401, never a silent fall back to the guest's lists.
- There is no `ON DELETE` on `user_id`: deleting an account has to delete its rows explicitly.

### Guest claim
Runs in `register`, `login` and `POST /auth/claim-guest`, in one transaction under the ledger lock.
- Watchlist, waiting alerts and log entries: the same entry is kept once.
- Position only on the device: moves with its log. Same quantity and cost: kept once.
- Different quantity or cost: the account's position stays. The guest's position **and its log** stay on the device, because adding two
  average costs or overwriting one would be wrong either way. The answer lists the symbols (`positions_conflicting`) and the app shows them.
- Merged lists may exceed the limits for adding. A hard cap equals the backup limits.
- A failing merge does not fail the sign-in: `guest_claim` is null and the app repeats it with `/auth/claim-guest` (idempotent).
- A device id is a bearer secret as before: whoever knows it can claim its guest data.

### Passwords and tokens
- Argon2id (64 MiB), at most two hashes at a time, NFKC normalised. Unknown e-mails cost the same time (decoy hash). Passwords and
  refresh tokens are `SecretStr`, SQL parameters are hidden from errors. Rules (`domain/passwords.py`): 8–128 characters, an
  upper-case and a lower-case letter, a digit, a special character. `mobile/src/lib/password.ts` shows the same rules; the server decides.
- Access token: JWT HS256, 15 minutes, signed with `AUTH_JWT_SECRET`. Every request also checks that the session is alive and the user
  active, so signing out works at once.
- Without `AUTH_JWT_SECRET` a random key is made at every start (warning in production). Sessions survive: refresh tokens are in the
  database. `deploy/ensure-secrets.sh` creates the key on the server.
- Refresh token: opaque, only its SHA-256 is stored, single use, 30 days sliding. A used-up token presented again after 30 seconds ends the
  session (theft). Inside 30 seconds it counts as a lost answer.
- Attempts are limited per address (20/min, sign-ups 30/h) and per e-mail and address (10 failures in 15 minutes).
- Security headers on every response; `no-store` on `/auth` and on answers to a token.

### Mobile
- Refresh token in `expo-secure-store` (Keystore / Keychain), access token in memory. The session is bound to the server address it came
  from; tokens are never sent to another one.
- One renewal at a time. A network error never signs out. A renewal the server refuses ends the session and shows the portal.
- When the owner changes, all cached answers are dropped.

New dependencies: `argon2-cffi`, `pyjwt`, `email-validator`, `expo-secure-store`.

## Limits
- No e-mail verification, password reset, password change or account deletion yet. A forgotten password cannot be recovered. These are
  needed before a public release.
- Sign-up tells that an address is taken. It is rate limited, not hidden.
- Limits and the parallel-hash cap are per process.
- The web build has no secure storage and keeps the refresh token in the browser. It is a development preview.
- If the answer of a renewal is lost and the app retries after more than 30 seconds, the user has to sign in again.
- Theme, palette and notification settings stay on the device; they were never on the server.
