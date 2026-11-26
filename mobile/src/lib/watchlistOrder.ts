import AsyncStorage from "@react-native-async-storage/async-storage";
import { useSyncExternalStore } from "react";

/**
 * The watchlist order chosen by dragging, kept on this device only. Assets missing from it (just added) keep the server
 * order (newest first) above the sorted ones; removed assets simply drop out.
 */
const KEY = "finance.watchlist.order.v1";

let order: readonly string[] = [];
let loaded = false;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

function load() {
  if (loaded) return;
  loaded = true;
  AsyncStorage.getItem(KEY)
    .then((raw) => {
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      if (
        Array.isArray(parsed) &&
        parsed.every((s) => typeof s === "string") &&
        order.length === 0
      ) {
        order = parsed;
        emit();
      }
    })
    .catch(() => undefined);
}

export function saveWatchlistOrder(symbols: readonly string[]): void {
  order = [...symbols];
  emit();
  AsyncStorage.setItem(KEY, JSON.stringify(order)).catch(() => undefined);
}

function subscribe(listener: () => void) {
  load();
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useWatchlistOrder(): readonly string[] {
  return useSyncExternalStore(
    subscribe,
    () => order,
    () => order,
  );
}

/** `items` in the saved order; pure. */
export function applyOrder<T extends { symbol: string }>(
  items: readonly T[],
  saved: readonly string[],
): T[] {
  const rank = new Map(saved.map((s, i) => [s, i]));
  const fresh = items.filter((i) => !rank.has(i.symbol));
  const known = items
    .filter((i) => rank.has(i.symbol))
    .sort((a, b) => (rank.get(a.symbol) ?? 0) - (rank.get(b.symbol) ?? 0));
  return [...fresh, ...known];
}

/** Moves the item at `from` to `to`; pure. */
export function move<T>(list: readonly T[], from: number, to: number): T[] {
  const next = [...list];
  const [item] = next.splice(from, 1);
  if (item !== undefined) next.splice(to, 0, item);
  return next;
}
