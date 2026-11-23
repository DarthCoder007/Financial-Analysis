import Constants from 'expo-constants';
import { Platform } from 'react-native';

import { resolveBaseUrl } from './baseUrl';

/**
 * Default backend address; the user can replace it on the device (server.ts).
 * 1. EXPO_PUBLIC_API_URL (mobile/.env) wins, except a loopback value on a phone (see 3).
 * 2. Web: same host as the page, port 8000 (http://localhost:8000 in dev).
 * 3. Native (Expo Go / dev build): the dev machine's LAN IP taken from Metro's hostUri, port 8000,
 *    so a physical phone on the same Wi-Fi reaches the backend without configuration.
 * 4. Standalone app: `extra.defaultApiUrl` of app.json.
 */
function resolveDefault(): string {
  const builtIn: unknown = Constants.expoConfig?.extra?.defaultApiUrl;
  return resolveBaseUrl({
    platform: Platform.OS,
    envUrl: process.env.EXPO_PUBLIC_API_URL,
    page: Platform.OS === 'web' && typeof window !== 'undefined' ? window.location : undefined,
    hostUri: Constants.expoConfig?.hostUri ?? Constants.expoGoConfig?.debuggerHost,
    builtIn: typeof builtIn === 'string' ? builtIn : undefined,
  });
}

function safeDefault(): string {
  try {
    return resolveDefault();
  } catch {
    return 'http://localhost:8000'; // unreadable app config: the user can still enter an address
  }
}

/** Runs while the bundle loads, so it must never throw. */
export const DEFAULT_SERVER_URL = safeDefault();
