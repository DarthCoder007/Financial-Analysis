import { useSyncExternalStore } from "react";

/** Which half of the home tab is shown. A store, so another tab (the radar P/L badge) can open the portfolio. */
export type HomeSection = "watchlist" | "portfolio";

let section: HomeSection = "watchlist";
const listeners = new Set<() => void>();

export function setHomeSection(next: HomeSection): void {
  if (next === section) return;
  section = next;
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useHomeSection(): HomeSection {
  return useSyncExternalStore(
    subscribe,
    () => section,
    () => "watchlist" as const,
  );
}
