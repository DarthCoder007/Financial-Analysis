import AsyncStorage from '@react-native-async-storage/async-storage';
import { useSyncExternalStore } from 'react';

import { parseServerUrl } from './baseUrl';
import type { Schemas } from './client';
import { DEFAULT_SERVER_URL } from './config';

/**
 * Address of the backend: the one saved on this device, otherwise the default (config.ts).
 * A standalone APK has no Metro address to derive it from, and the computer's LAN IP can change.
 */
const KEY = 'finance.server.v1';
const TEST_TIMEOUT_MS = 8_000;

type State = { url: string; custom: boolean; ready: boolean };
let state: State = { url: DEFAULT_SERVER_URL, custom: false, ready: false };
const listeners = new Set<() => void>();
let loading: Promise<void> | null = null;

function update(next: State) {
  state = next;
  listeners.forEach((notify) => notify());
}

/** Reads the saved address once; also used by the background task, which has no UI. */
export function loadServer(): Promise<void> {
  loading ??= readSaved().then((saved) => {
    update(saved ? { url: saved, custom: true, ready: true } : { ...state, ready: true });
  });
  return loading;
}

async function readSaved(): Promise<string | null> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    return raw ? parseServerUrl(raw) : null;
  } catch {
    return null; // storage unavailable: use the default
  }
}

export function serverUrl(): string {
  return state.url;
}

/** Saves the address on the device; null goes back to the default. */
export async function saveServer(url: string | null): Promise<void> {
  if (url === null) await AsyncStorage.removeItem(KEY);
  else await AsyncStorage.setItem(KEY, url);
  update({ url: url ?? DEFAULT_SERVER_URL, custom: url !== null, ready: true });
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

export function useServer(): State {
  return useSyncExternalStore(subscribe, () => state, () => state);
}

export type ServerCheck =
  | { ok: true; ms: number; version: string }
  | { ok: false; reason: 'unreachable' | 'timeout' | 'not_backend' | 'server_error' };

/** GET /api/v1/health of an address that is not necessarily the saved one. */
export async function checkServer(url: string): Promise<ServerCheck> {
  const controller = new AbortController();
  let expired = false;
  const timer = setTimeout(() => {
    expired = true;
    controller.abort();
  }, TEST_TIMEOUT_MS);
  const started = Date.now();
  try {
    const response = await fetch(`${url}/api/v1/health`, { signal: controller.signal });
    const text = await response.text();
    if (response.status >= 500) return { ok: false, reason: 'server_error' };
    const body = parseHealth(text);
    return response.ok && body
      ? { ok: true, ms: Date.now() - started, version: body.version }
      : { ok: false, reason: 'not_backend' };
  } catch {
    return { ok: false, reason: expired ? 'timeout' : 'unreachable' };
  } finally {
    clearTimeout(timer);
  }
}

function parseHealth(text: string): Pick<Schemas['HealthResponse'], 'app' | 'version'> | null {
  try {
    const body: unknown = JSON.parse(text);
    if (typeof body !== 'object' || body === null || !('app' in body) || !('version' in body)) return null;
    return body.app === 'finance-backend' && typeof body.version === 'string'
      ? { app: body.app, version: body.version }
      : null;
  } catch {
    return null; // a router's login page, another web server…
  }
}
