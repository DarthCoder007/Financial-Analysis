import { keepPreviousData, useInfiniteQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { $api, fetchClient, type KapAlert, type PriceInterval, type PriceRange, type Watchlist, type WatchlistEntry } from './client';
import { useDeviceId } from './device';

/** A real-time feed is polled while its market is open (the server caches it just as long). */
const LIVE_MS = 60_000;
const WATCHLIST_KEY = ['get', '/api/v1/watchlist'] as const;
/** Add and remove answer with the whole list: run them one at a time so the last answer is complete. */
const WATCHLIST_WRITES = { id: 'watchlist' };

export function useWatchlist() {
  const deviceId = useDeviceId();
  const query = $api.useQuery(
    'get',
    '/api/v1/watchlist',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    // Prices are refreshed on the server every 10 min; KAP badges appear without pulling.
    { enabled: !!deviceId, staleTime: 60_000, refetchInterval: 5 * 60_000, refetchOnWindowFocus: true },
  );
  return { ...query, deviceId };
}

function useStoreWatchlist() {
  const qc = useQueryClient();
  return async (data: Watchlist) => {
    // A poll that started before this write would otherwise overwrite it with an older list.
    await qc.cancelQueries({ queryKey: WATCHLIST_KEY });
    qc.setQueriesData({ queryKey: WATCHLIST_KEY }, data);
  };
}

export function useAddToWatchlist() {
  const deviceId = useDeviceId();
  const store = useStoreWatchlist();
  const m = $api.useMutation('post', '/api/v1/watchlist', { onSuccess: store, scope: WATCHLIST_WRITES });
  return {
    ...m,
    add: (symbol: string) =>
      deviceId && m.mutate({ body: { symbol }, params: { header: { 'X-Device-Id': deviceId } } }),
  };
}

export function useRemoveFromWatchlist() {
  const deviceId = useDeviceId();
  const store = useStoreWatchlist();
  const m = $api.useMutation('delete', '/api/v1/watchlist/{symbol}', { onSuccess: store, scope: WATCHLIST_WRITES });
  return {
    ...m,
    remove: (symbol: string) =>
      deviceId &&
      m.mutate({ params: { path: { symbol }, header: { 'X-Device-Id': deviceId } } }),
  };
}

export function useMarkKapSeen() {
  const deviceId = useDeviceId();
  const qc = useQueryClient();
  const m = $api.useMutation('post', '/api/v1/watchlist/{symbol}/kap-seen', {
    onSuccess: async (_, { params, body }) => {
      await qc.cancelQueries({ queryKey: WATCHLIST_KEY }); // an older poll would bring the badge back
      const seen = (e: WatchlistEntry) =>
        e.symbol === params.path.symbol && e.new_kap?.scored_until === body.scored_until;
      qc.setQueriesData<Watchlist>(
        { queryKey: WATCHLIST_KEY },
        (list) => list && { ...list, items: list.items.map((e) => (seen(e) ? { ...e, new_kap: null } : e)) },
      );
    },
  });
  return (symbol: string, alert: KapAlert) =>
    deviceId &&
    m.mutate({
      params: { path: { symbol }, header: { 'X-Device-Id': deviceId } },
      body: { scored_until: alert.scored_until },
    });
}

export function useInvalidateWatchlist() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: WATCHLIST_KEY });
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

export function useAssetSearch(query: string) {
  const q = useDebounced(query.trim());
  return $api.useQuery(
    'get',
    '/api/v1/assets/search',
    { params: { query: { q, limit: 20 } } },
    { enabled: q.length >= 1, placeholderData: keepPreviousData, staleTime: 5 * 60_000 },
  );
}

export function usePrices(symbol: string, range: PriceRange, interval: PriceInterval = '1d', enabled = true) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/prices',
    { params: { path: { symbol }, query: { interval, range } } },
    {
      enabled,
      staleTime: (q) => (q.state.data?.provenance.is_realtime ? LIVE_MS : 5 * 60_000),
      refetchInterval: (q) => (q.state.data?.provenance.is_realtime ? LIVE_MS : false),
      placeholderData: keepPreviousData,
    },
  );
}

export function useIndicators(symbol: string, range: PriceRange, interval: PriceInterval, enabled: boolean) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/indicators',
    { params: { path: { symbol }, query: { interval, range, set: 'rsi14,macd' } } },
    { enabled, staleTime: 5 * 60_000, placeholderData: keepPreviousData },
  );
}

/** Runs the live analysis (10–30 s on a cold cache, then stored and reused for 30 min server-side). */
export function useAnalysis(symbol: string, enabled: boolean) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/analysis',
    { params: { path: { symbol }, query: { horizon: 'short' } } },
    { enabled, staleTime: 30 * 60_000, retry: 0 },
  );
}

export type NewsKind = 'all' | 'news' | 'kap_disclosure';

export function useNewsFeed(kind: NewsKind) {
  return useInfiniteQuery({
    queryKey: ['news-feed', kind],
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam, signal }) => {
      const { data, error } = await fetchClient.GET('/api/v1/news/feed', {
        params: {
          query: {
            limit: 30,
            cursor: pageParam,
            kind: kind === 'all' ? undefined : [kind],
          },
        },
        signal,
      });
      if (error || !data) throw error ?? new Error('empty response');
      return data;
    },
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 2 * 60_000,
  });
}
