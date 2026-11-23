import type { WatchlistEntry } from '@/api/client';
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
