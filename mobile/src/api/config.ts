import Constants from 'expo-constants';
import { Platform } from 'react-native';

/**
 * Backend base URL.
 * 1. EXPO_PUBLIC_API_URL (mobile/.env) wins.
 * 2. Web: same host as the page, port 8000 (http://localhost:8000 in dev).
 * 3. Native (Expo Go / dev build): the dev machine's LAN IP taken from Metro's hostUri, port 8000,
 *    so a physical phone on the same Wi-Fi reaches the backend without configuration.
 */
function resolveBaseUrl(): string {
  const fromEnv = process.env.EXPO_PUBLIC_API_URL;
  if (fromEnv) return fromEnv.replace(/\/+$/, '');
  if (Platform.OS === 'web' && typeof window !== 'undefined') {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  const host = Constants.expoConfig?.hostUri?.split(':')[0];
  return host ? `http://${host}:8000` : 'http://localhost:8000';
}

export const API_BASE_URL = resolveBaseUrl();
