import AsyncStorage from '@react-native-async-storage/async-storage';
import { useSyncExternalStore } from 'react';

import { acceptLanguage } from '@/i18n';
import { deleteSecret, readSecret, writeSecret } from '@/lib/secretStore';

import { SessionEndedError } from './errors';
import type { components } from './schema';
import { serverUrl, useServer } from './server';
import { clientPool, fetchWithTimeout } from './transport';

/**
 * Optional account. Without one the app works as a guest (X-Device-Id); with one every request carries an access
 * token, which is renewed here. The refresh token lives in the secure store, the access token only in memory.
 */
type AuthSession = components['schemas']['AuthSession'];
export type UserProfile = components['schemas']['UserProfile'];
export type GuestClaim = components['schemas']['GuestClaimResult'];

const SESSION_KEY = 'finance.auth.session.v1';
const GUEST_KEY = 'finance.auth.guest';
/** An access token this close to its end is renewed first. */
const MARGIN_MS = 30_000;

/** `server`: tokens are never sent to another address the user enters later. */
type Session = { server: string; refreshToken: string; user: UserProfile };
type State = {
  ready: boolean;
  session: Session | null;
  /** The user chose to go on without an account. */
  guest: boolean;
  /** The server ended the session (expired, or signed out elsewhere). */
  ended: boolean;
  /** What moved from the guest to the account at the last sign-in; null when there is nothing to tell. */
  claim: GuestClaim | null;
};
let state: State = { ready: false, session: null, guest: false, ended: false, claim: null };
let access: { token: string; until: number } | null = null;
const listeners = new Set<() => void>();
let loading: Promise<void> | null = null;

/** Called when other lists belong to the user than before; `entered`: they are on screen. */
let ownerChanged: (entered: boolean) => void = () => undefined;
export function onOwnerChange(callback: (entered: boolean) => void): void {
  ownerChanged = callback;
}

function update(patch: Partial<State>) {
  const before = state;
  state = { ...state, ...patch };
  if (before.ready && before.session?.user.id !== state.session?.user.id) ownerChanged(state.session !== null || state.guest);
  listeners.forEach((notify) => notify());
}

/** Requests without a token: sign-in, renewal, sign-out. */
const plainClient = clientPool(fetchWithTimeout);
export const authClient = () => plainClient(serverUrl());

// ── storage ───────────────────────────────────────────
function parseSession(raw: string | null): Session | null {
  if (!raw) return null;
  const value: unknown = JSON.parse(raw);
  if (typeof value !== 'object' || value === null) return null;
  const { server, refreshToken, user } = value as Partial<Session>;
  return typeof server === 'string' && typeof refreshToken === 'string' && typeof user?.email === 'string'
    ? { server, refreshToken, user }
    : null;
}

async function readSession(): Promise<Session | null> {
  try {
    return parseSession(await readSecret(SESSION_KEY));
  } catch {
    return null; // unreadable (a restored phone has other keys): sign in again
  }
}

/** Reads the saved session once; also used by the background task, which has no UI. */
export function loadSession(): Promise<void> {
  loading ??= Promise.all([readSession(), AsyncStorage.getItem(GUEST_KEY).catch(() => null)]).then(([session, guest]) => {
    update({ ready: true, session, guest: guest === '1' });
  });
  return loading;
}

async function store(session: Session | null): Promise<void> {
  try {
    if (session) await writeSecret(SESSION_KEY, JSON.stringify(session));
    else await deleteSecret(SESSION_KEY);
  } catch {
    // storage unavailable: the session lasts until the app is closed
  }
}

async function storeGuest(on: boolean): Promise<void> {
  await (on ? AsyncStorage.setItem(GUEST_KEY, '1') : AsyncStorage.removeItem(GUEST_KEY)).catch(() => undefined);
}

// ── changes ───────────────────────────────────────────
async function adopt(answer: AuthSession, server: string, patch: Partial<State> = {}): Promise<void> {
  const session = { server, refreshToken: answer.refresh_token, user: answer.user };
  access = { token: answer.access_token, until: Date.now() + answer.expires_in * 1000 };
  update({ session, ...patch });
  await store(session);
}

function worthTelling(claim: GuestClaim): boolean {
  return claim.watchlist_added + claim.positions_added + claim.transactions_added + claim.price_alerts_added + claim.positions_conflicting.length > 0;
}

export async function signedIn(answer: AuthSession, server: string): Promise<void> {
  const claim = answer.guest_claim;
  await adopt(answer, server, { guest: false, ended: false, claim: claim && worthTelling(claim) ? claim : null });
  await storeGuest(false);
}

export function setClaim(claim: GuestClaim | null): void {
  update({ claim: claim && worthTelling(claim) ? claim : null });
}

export async function continueAsGuest(): Promise<void> {
  update({ guest: true, ended: false });
  await storeGuest(true);
}

/** Forgets the session here at once; the server is told as soon as it can be reached. */
export async function signOut(): Promise<void> {
  const session = state.session;
  access = null;
  update({ session: null, guest: false, ended: false, claim: null });
  await store(null);
  if (!session) return;
  const body = { refresh_token: session.refreshToken };
  await plainClient(session.server).POST('/api/v1/auth/logout', { body }).catch(() => undefined);
}

async function end(session: Session): Promise<void> {
  if (state.session !== session) return; // signed in again meanwhile
  access = null;
  update({ session: null, ended: true, claim: null });
  await store(null);
}

// ── tokens ────────────────────────────────────────────
let renewing: Promise<string> | null = null;

async function renew(session: Session): Promise<string> {
  const { data, error } = await plainClient(session.server).POST('/api/v1/auth/refresh', {
    body: { refresh_token: session.refreshToken },
  });
  if (state.session !== session) throw new SessionEndedError('Signed out'); // meanwhile
  if (data) {
    await adopt(data, session.server);
    return data.access_token;
  }
  if (error?.error.code === 'UNAUTHORIZED') {
    await end(session);
    throw new SessionEndedError('Session ended');
  }
  throw error ?? new Error('empty response');
}

/** Token for the current server, null for a guest. Never falls back to the guest's lists when the account's
 *  token cannot be renewed: the request fails instead. `rejected` is a token the server refused. */
export async function accessToken(rejected?: string): Promise<string | null> {
  await loadSession();
  const { session } = state;
  if (!session || session.server !== serverUrl()) return null;
  if (access && access.token !== rejected && access.until - Date.now() > MARGIN_MS) return access.token;
  renewing ??= renew(session).finally(() => {
    renewing = null;
  });
  return renewing;
}

/** fetch for everything but /auth: adds the token and renews it once when the server refuses it. */
export async function authorizedFetch(request: Request): Promise<Response> {
  // Texts written by the server (disclaimers, trend sentences, analyses) come in the app language.
  request.headers.set('Accept-Language', acceptLanguage());
  const token = await accessToken();
  if (!token) return fetchWithTimeout(request);
  const again = request.clone(); // a body can be read once
  request.headers.set('Authorization', `Bearer ${token}`);
  const response = await fetchWithTimeout(request);
  if (response.status !== 401) return response;
  const fresh = await accessToken(token);
  if (!fresh) throw new SessionEndedError('Signed out');
  again.headers.set('Authorization', `Bearer ${fresh}`);
  return fetchWithTimeout(again);
}

// ── React ─────────────────────────────────────────────
function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

export function useSession() {
  const current = useSyncExternalStore(subscribe, () => state, () => state);
  const server = useServer();
  const user = current.session?.server === server.url ? current.session.user : null;
  return { ...current, user, entered: user !== null || current.guest };
}
