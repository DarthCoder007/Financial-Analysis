import * as SecureStore from 'expo-secure-store';

/** Encrypted with a key of the Android Keystore / iOS Keychain; never part of a device backup. */
const OPTIONS = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

export function readSecret(key: string): Promise<string | null> {
  return SecureStore.getItemAsync(key, OPTIONS);
}

export function writeSecret(key: string, value: string): Promise<void> {
  return SecureStore.setItemAsync(key, value, OPTIONS);
}

export function deleteSecret(key: string): Promise<void> {
  return SecureStore.deleteItemAsync(key, OPTIONS);
}
