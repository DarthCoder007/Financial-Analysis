import type { Provenance, WatchlistEntry } from '@/api/client';
import type { Problem } from '@/api/errors';

import { shortDate } from './format';

/** Bars are stamped 00:00 UTC of their day, so a three-day weekend reaches 4+ days before trading. */
const STALE_DAYS = 5;
const DAY_MS = 86_400_000;

export function isStale(dataAsOf: string): boolean {
  return Date.now() - Date.parse(dataAsOf) > STALE_DAYS * DAY_MS;
}

export function staleNotice(dataAsOf: string): Problem {
  return {
    title: 'Veriler gecikmeli olabilir',
    message: `Son fiyat ${shortDate(dataAsOf)} tarihli. Piyasa tatilse bu normaldir; değilse veri kaynağı gecikiyor olabilir.`,
  };
}

/** A copy older than this is no longer "live" (the app was in the background or offline). */
const LIVE_MAX_AGE_MS = 3 * 60_000;

/** Where a price comes from and how late it is, e.g. "Twelve Data · Anlık". */
export function feedInfo(p: Provenance): { label: string; live: boolean } {
  const source = p.provider_source ?? p.source;
  if (p.price_kind === 'nav') return { label: `${source} · Günde tek fiyat`, live: false };
  const live = !!p.is_realtime && Date.now() - Date.parse(p.fetched_at) < LIVE_MAX_AGE_MS;
  const delay =
    live ? 'Anlık'
    : p.delayed_minutes === null ? 'Gecikme süresi bilinmiyor'
    : p.delayed_minutes === 0 ? 'Anlığa yakın'
    : `${p.delayed_minutes} dk gecikmeli`;
  return { label: `${source} · ${delay}`, live };
}

/** The single most useful data-quality note about a loaded watchlist, or null. */
export function watchlistNotice(items: readonly WatchlistEntry[]): Problem | null {
  const missing = items.filter((i) => i.quote_error && i.quote_error !== 'SYMBOL_NOT_FOUND');
  if (missing.length > 0) {
    return {
      title: 'Bazı fiyatlar alınamadı',
      message: `${missing.length} varlığın fiyatı şu an gelmiyor. Aşağı çekerek yenileyebilirsiniz.`,
    };
  }
  const stale = items.flatMap((i) => (i.quote && isStale(i.quote.data_as_of) ? [i.quote.data_as_of] : []));
  const oldest = stale.sort()[0];
  return oldest ? staleNotice(oldest) : null;
}
