import type { Provenance, WatchlistEntry } from '@/api/client';
import type { Problem } from '@/api/errors';
import { tx } from '@/i18n';

import { shortDate } from './format';

/** Bars are stamped 00:00 UTC of their day, so a three-day weekend reaches 4+ days before trading. */
const STALE_DAYS = 5;
const DAY_MS = 86_400_000;

export function isStale(dataAsOf: string): boolean {
  return Date.now() - Date.parse(dataAsOf) > STALE_DAYS * DAY_MS;
}

export function staleNotice(dataAsOf: string): Problem {
  const day = shortDate(dataAsOf);
  return {
    title: tx('Veriler gecikmeli olabilir', 'Data may be delayed'),
    message: tx(
      `Son fiyat ${day} tarihli. Piyasa tatilse bu normaldir; değilse veri kaynağı gecikiyor olabilir.`,
      `The last price is from ${day}. That is normal on a market holiday; otherwise the data source may be late.`,
    ),
  };
}

/** A copy older than this is no longer "live" (the app was in the background or offline). */
const LIVE_MAX_AGE_MS = 3 * 60_000;

/** Where a price comes from and how late it is, e.g. "Twelve Data · Anlık". */
export function feedInfo(p: Provenance): { label: string; live: boolean } {
  const source = p.provider_source ?? p.source;
  if (p.price_kind === 'nav') return { label: `${source} · ${tx('Günde tek fiyat', 'One price a day')}`, live: false };
  const live = !!p.is_realtime && Date.now() - Date.parse(p.fetched_at) < LIVE_MAX_AGE_MS;
  const delay =
    live ? tx('Anlık', 'Live')
    : p.delayed_minutes === null ? tx('Gecikme süresi bilinmiyor', 'Delay unknown')
    : p.delayed_minutes === 0 ? tx('Anlığa yakın', 'Near real time')
    : tx(`${p.delayed_minutes} dk gecikmeli`, `${p.delayed_minutes} min delayed`);
  return { label: `${source} · ${delay}`, live };
}

/** The single most useful data-quality note about a loaded watchlist, or null. */
export function watchlistNotice(items: readonly WatchlistEntry[]): Problem | null {
  const missing = items.filter((i) => i.quote_error && i.quote_error !== 'SYMBOL_NOT_FOUND');
  if (missing.length > 0) {
    return {
      title: tx('Bazı fiyatlar alınamadı', 'Some prices could not be loaded'),
      message: tx(
        `${missing.length} varlığın fiyatı şu an gelmiyor. Aşağı çekerek yenileyebilirsiniz.`,
        `No price for ${missing.length} assets right now. Pull down to refresh.`,
      ),
    };
  }
  const stale = items.flatMap((i) => (i.quote && isStale(i.quote.data_as_of) ? [i.quote.data_as_of] : []));
  const oldest = stale.sort()[0];
  return oldest ? staleNotice(oldest) : null;
}
