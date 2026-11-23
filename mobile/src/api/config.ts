import Constants from 'expo-constants';
import { Platform } from 'react-native';

import { hostOf, isLoopback, resolveBaseUrl } from './baseUrl';

/**
 * Backend base URL.
 * 1. EXPO_PUBLIC_API_URL (mobile/.env) wins, except a loopback value on a phone (see 3).
 * 2. Web: same host as the page, port 8000 (http://localhost:8000 in dev).
 * 3. Native (Expo Go / dev build): the dev machine's LAN IP taken from Metro's hostUri, port 8000,
 *    so a physical phone on the same Wi-Fi reaches the backend without configuration.
 */
export const API_BASE_URL = resolveBaseUrl({
  platform: Platform.OS,
  envUrl: process.env.EXPO_PUBLIC_API_URL,
  page: Platform.OS === 'web' && typeof window !== 'undefined' ? window.location : undefined,
  hostUri: Constants.expoConfig?.hostUri ?? Constants.expoGoConfig?.debuggerHost,
});

/** True when a phone would be calling itself (Metro not in LAN mode and no explicit URL). */
export const API_IS_LOOPBACK_ON_DEVICE = Platform.OS !== 'web' && isLoopback(hostOf(API_BASE_URL));
