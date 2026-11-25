import AsyncStorage from '@react-native-async-storage/async-storage';

/** Browsers have no secure storage. The web build is a development preview (ADR 0018). */
export function readSecret(key: string): Promise<string | null> {
  return AsyncStorage.getItem(key);
}

export function writeSecret(key: string, value: string): Promise<void> {
  return AsyncStorage.setItem(key, value);
}

export function deleteSecret(key: string): Promise<void> {
  return AsyncStorage.removeItem(key);
}
