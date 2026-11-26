import { useSyncExternalStore } from 'react';

/**
 * Height of the radar banner that floats above the tab bar (0 while hidden). The floating "AI Haber Özeti" button and the
 * bottom padding of the watchlist read it, so that the banner never covers them: the two stack vertically.
 */
let bannerHeight = 0;
const listeners = new Set<() => void>();

export function setRadarBannerHeight(height: number): void {
  const next = Math.max(0, Math.round(height));
  if (next === bannerHeight) return;
  bannerHeight = next;
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useRadarBannerHeight(): number {
  return useSyncExternalStore(subscribe, () => bannerHeight, () => 0);
}
