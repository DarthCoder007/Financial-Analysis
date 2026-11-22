import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Crypto from 'expo-crypto';
import { useEffect, useState } from 'react';

/** Anonymous per-install id for X-Device-Id (MVP watchlist; backend pattern ^[A-Za-z0-9_-]{8,64}$). */
const KEY = 'finance.deviceId';
const VALID = /^[A-Za-z0-9_-]{8,64}$/;
let pending: Promise<string> | null = null;

export function getDeviceId(): Promise<string> {
  pending ??= (async () => {
    try {
      const stored = await AsyncStorage.getItem(KEY);
      if (stored && VALID.test(stored)) return stored;
    } catch {
      // storage unavailable: fall through and use a fresh (session-only) id
    }
    const id = Crypto.randomUUID().replace(/-/g, '');
    await AsyncStorage.setItem(KEY, id).catch(() => undefined);
    return id;
  })();
  return pending;
}

export function useDeviceId(): string | undefined {
  const [id, setId] = useState<string>();
  useEffect(() => {
    let alive = true;
    getDeviceId().then((v) => alive && setId(v));
    return () => {
      alive = false;
    };
  }, []);
  return id;
}
