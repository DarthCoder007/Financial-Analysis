import AsyncStorage from '@react-native-async-storage/async-storage';
import { useSyncExternalStore } from 'react';
import { Platform } from 'react-native';

/**
 * Turkish and English. The language follows the device (Turkish only when the device is Turkish) until a choice is made in
 * Settings → Dil / Language; the choice is kept on the device.
 *
 * Texts sit next to the code that shows them, as a pair: `tx('Takip', 'Watchlist')`. Both halves are required, so a
 * missing translation is a type error, and a sentence is never split from the one that translates it. Lookup tables
 * use `localized({ tr: {...}, en: {...} })`: both must have the same keys.
 *
 * Changing the language re-mounts the app (`app/_layout.tsx` keys it by language) and drops the cached server responses,
 * which carry texts in the language they were asked in. So nothing needs to subscribe: reading the language while
 * rendering is enough.
 */
export type Lang = 'tr' | 'en';
export const LANGS: readonly Lang[] = ['tr', 'en'];
const KEY = 'finance.lang.v1';

function deviceLang(): Lang {
  let tag = '';
  try {
    tag =
      Platform.OS === 'web' && typeof navigator !== 'undefined'
        ? navigator.language
        : Intl.DateTimeFormat().resolvedOptions().locale;
  } catch {
    tag = '';
  }
  return tag.toLowerCase().startsWith('tr') ? 'tr' : 'en';
}

let lang: Lang = deviceLang();
let ready = false;
let loading: Promise<void> | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

/** Reads the saved choice once; until then the device language is used. */
export function loadLang(): Promise<void> {
  loading ??= AsyncStorage.getItem(KEY)
    .then((saved) => {
      if (saved === 'tr' || saved === 'en') lang = saved;
    })
    .catch(() => undefined)
    .finally(() => {
      ready = true;
      emit();
    });
  return loading;
}

export function getLang(): Lang {
  return lang;
}

export function setLang(next: Lang): void {
  if (next === lang) return;
  lang = next;
  AsyncStorage.setItem(KEY, next).catch(() => undefined);
  emit();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, () => lang, () => lang);
}

export function useLangReady(): boolean {
  return useSyncExternalStore(subscribe, () => ready, () => ready);
}

/** The text in the current language. */
export function tx(tr: string, en: string): string {
  return lang === 'tr' ? tr : en;
}

/**
 * A lookup table per language, used like a plain object: `STATUS_WORD[status]`. The language is read at every access.
 */
export function localized<T extends object>(table: { tr: T; en: T }): T {
  return new Proxy(table.tr, {
    get: (_target, key) => Reflect.get(table[lang], key),
    has: (_target, key) => Reflect.has(table[lang], key),
    ownKeys: () => Reflect.ownKeys(table[lang]),
    getOwnPropertyDescriptor: (_target, key) => Reflect.getOwnPropertyDescriptor(table[lang], key),
  });
}

/** A list per language (arrays cannot be proxied safely for every array method). */
export function localizedList<T>(lists: { tr: readonly T[]; en: readonly T[] }): () => readonly T[] {
  return () => lists[lang];
}

/** Number separators of the language: Turkish 1.250,50 — English 1,250.50. */
export function separators(): { group: string; decimal: string } {
  return lang === 'tr' ? { group: '.', decimal: ',' } : { group: ',', decimal: '.' };
}

/** Value for the `Accept-Language` header. */
export function acceptLanguage(): string {
  return lang;
}
