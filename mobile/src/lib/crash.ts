import { useSyncExternalStore } from 'react';

/** Last fatal JavaScript error; CrashGuard shows it instead of letting Android close the app. */
let current: Error | null = null;
const listeners = new Set<() => void>();

function set(error: Error | null) {
  current = error;
  listeners.forEach((notify) => notify());
}

export function toError(value: unknown): Error {
  if (value instanceof Error) return value;
  return new Error(typeof value === 'string' ? value : 'Bilinmeyen hata');
}

export function reportCrash(value: unknown): void {
  set(toError(value));
}

export function clearCrash(): void {
  set(null);
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

export function useCrash(): Error | null {
  return useSyncExternalStore(subscribe, () => current, () => null);
}

/**
 * Errors outside rendering (timers, event handlers, module code). In release builds React Native's
 * own handler closes the app; in development it shows the red box, which stays.
 */
export function installGlobalHandler(): void {
  if (__DEV__ || typeof ErrorUtils === 'undefined') return;
  const previous = ErrorUtils.getGlobalHandler();
  ErrorUtils.setGlobalHandler((error: unknown, isFatal?: boolean) => {
    if (isFatal) reportCrash(error);
    else previous(toError(error), false);
  });
}
