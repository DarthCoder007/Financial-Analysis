import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { writeBackup } from '@/lib/backup';

import {
  $api,
  type Backup,
  fetchClient,
  type KapAlert,
  type Portfolio,
  type PortfolioPosition,
  type PriceAlertInput,
  type PriceAlertList,
  type PriceInterval,
  type PriceRange,
  type PriceSeries,
  type RadarSetup,
  type TransactionInput,
  type TransactionLog,
  type Watchlist,
  type WatchlistEntry,
} from './client';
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

const PORTFOLIO_KEY = ['get', '/api/v1/portfolio'] as const;
const PERFORMANCE_KEY = ['get', '/api/v1/portfolio/performance'] as const;
const HEALTH_KEY = ['get', '/api/v1/portfolio/health'] as const;
const RADAR_KEY = ['get', '/api/v1/radar'] as const;
const PORTFOLIO_WRITES = { id: 'portfolio' };

export function usePortfolio() {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/portfolio',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: !!deviceId, staleTime: 60_000, refetchInterval: 5 * 60_000, refetchOnWindowFocus: true },
  );
}

/** Profit/loss of the open positions over a day, a week, a month and in total (daily closes). */
export function usePortfolioPerformance(enabled = true) {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/portfolio/performance',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: enabled && !!deviceId, staleTime: 5 * 60_000, refetchInterval: 10 * 60_000, refetchOnWindowFocus: true },
  );
}

/** Spread of the open positions: markets, currency, concentration (computed by code, no AI). */
export function usePortfolioHealth(enabled = true) {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/portfolio/health',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: enabled && !!deviceId, staleTime: 5 * 60_000, refetchInterval: 10 * 60_000, refetchOnWindowFocus: true },
  );
}

function useStorePortfolio() {
  const qc = useQueryClient();
  return async (data: Portfolio) => {
    await qc.cancelQueries({ queryKey: PORTFOLIO_KEY }); // see useStoreWatchlist
    qc.setQueriesData({ queryKey: PORTFOLIO_KEY }, data);
    void qc.invalidateQueries({ queryKey: RADAR_KEY }); // "in your portfolio" marks and the banner
    void qc.invalidateQueries({ queryKey: TRANSACTIONS_KEY }); // an edit decides what can be undone
    void qc.invalidateQueries({ queryKey: PERFORMANCE_KEY });
    void qc.invalidateQueries({ queryKey: HEALTH_KEY });
    void qc.invalidateQueries({ queryKey: ['news-feed'] }); // the "Portföyüm" filter
  };
}

export function usePutPosition() {
  const deviceId = useDeviceId();
  const store = useStorePortfolio();
  const m = $api.useMutation('put', '/api/v1/portfolio/{symbol}', { onSuccess: store, scope: PORTFOLIO_WRITES });
  return {
    ...m,
    put: (symbol: string, quantity: number, averageCost: number, onDone: () => void) =>
      deviceId &&
      m.mutate(
        {
          params: { path: { symbol }, header: { 'X-Device-Id': deviceId } },
          body: { quantity, average_cost: averageCost },
        },
        { onSuccess: onDone },
      ),
  };
}

export function useRemovePosition() {
  const deviceId = useDeviceId();
  const store = useStorePortfolio();
  const m = $api.useMutation('delete', '/api/v1/portfolio/{symbol}', { onSuccess: store, scope: PORTFOLIO_WRITES });
  return {
    ...m,
    remove: (symbol: string, onDone: () => void) =>
      deviceId && m.mutate({ params: { path: { symbol }, header: { 'X-Device-Id': deviceId } } }, { onSuccess: onDone }),
  };
}

export function useMarkAlertsSeen() {
  const deviceId = useDeviceId();
  const qc = useQueryClient();
  const m = $api.useMutation('post', '/api/v1/portfolio/{symbol}/alerts-seen', {
    onSuccess: async (_, { params, body }) => {
      await qc.cancelQueries({ queryKey: PORTFOLIO_KEY }); // an older poll would bring the badges back
      const seen = (p: PortfolioPosition) => p.symbol === params.path.symbol && p.alerts_until === body.until;
      qc.setQueriesData<Portfolio>(
        { queryKey: PORTFOLIO_KEY },
        (data) =>
          data && {
            ...data,
            positions: data.positions.map((p) =>
              seen(p) ? { ...p, new_radar: null, negative_kap: null, alerts_until: null } : p,
            ),
          },
      );
    },
  });
  return (symbol: string, until: string) =>
    deviceId && m.mutate({ params: { path: { symbol }, header: { 'X-Device-Id': deviceId } }, body: { until } });
}

const TRANSACTIONS_KEY = ['get', '/api/v1/portfolio/transactions'] as const;

/** Log of one asset, or of all of them. */
export function useTransactions(symbol?: string) {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/portfolio/transactions',
    { params: { header: { 'X-Device-Id': deviceId ?? '' }, query: { symbol, limit: 1000 } } },
    { enabled: !!deviceId && symbol !== '', staleTime: 60_000 },
  );
}

/** The position changes with the log: the portfolio is loaded again before the write counts as done. */
function useStoreTransactions() {
  const qc = useQueryClient();
  return async (data: TransactionLog) => {
    await qc.cancelQueries({ queryKey: TRANSACTIONS_KEY });
    qc.setQueriesData<TransactionLog>({ queryKey: TRANSACTIONS_KEY }, (old) => (old?.symbol === data.symbol ? data : old));
    void qc.invalidateQueries({
      queryKey: TRANSACTIONS_KEY,
      predicate: (q) => (q.state.data as TransactionLog | undefined)?.symbol === null, // the log of all assets
    });
    void qc.invalidateQueries({ queryKey: RADAR_KEY });
    void qc.invalidateQueries({ queryKey: PERFORMANCE_KEY });
    void qc.invalidateQueries({ queryKey: HEALTH_KEY });
    await qc.invalidateQueries({ queryKey: PORTFOLIO_KEY });
  };
}

export function useAddTransaction() {
  const deviceId = useDeviceId();
  const store = useStoreTransactions();
  const m = $api.useMutation('post', '/api/v1/portfolio/transactions', { onSuccess: store, scope: PORTFOLIO_WRITES });
  return {
    ...m,
    add: (body: TransactionInput, onDone: () => void) =>
      deviceId && m.mutate({ body, params: { header: { 'X-Device-Id': deviceId } } }, { onSuccess: onDone }),
  };
}

export function useUndoTransaction() {
  const deviceId = useDeviceId();
  const store = useStoreTransactions();
  const m = $api.useMutation('delete', '/api/v1/portfolio/transactions/{transaction_id}', { onSuccess: store, scope: PORTFOLIO_WRITES });
  return {
    ...m,
    undo: (id: number) =>
      deviceId && m.mutate({ params: { path: { transaction_id: id }, header: { 'X-Device-Id': deviceId } } }),
  };
}

const PRICE_ALERTS_KEY = ['get', '/api/v1/price-alerts'] as const;
const PRICE_ALERT_WRITES = { id: 'price-alerts' };

export function usePriceAlerts() {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/price-alerts',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: !!deviceId, staleTime: 60_000, refetchInterval: 5 * 60_000, refetchOnWindowFocus: true },
  );
}

function useStorePriceAlerts() {
  const qc = useQueryClient();
  return async (data: PriceAlertList) => {
    await qc.cancelQueries({ queryKey: PRICE_ALERTS_KEY }); // see useStoreWatchlist
    qc.setQueriesData({ queryKey: PRICE_ALERTS_KEY }, data);
  };
}

export function useAddPriceAlert() {
  const deviceId = useDeviceId();
  const store = useStorePriceAlerts();
  const m = $api.useMutation('post', '/api/v1/price-alerts', { onSuccess: store, scope: PRICE_ALERT_WRITES });
  return {
    ...m,
    add: (body: PriceAlertInput, onDone: () => void) =>
      deviceId && m.mutate({ body, params: { header: { 'X-Device-Id': deviceId } } }, { onSuccess: onDone }),
  };
}

export function useRemovePriceAlert() {
  const deviceId = useDeviceId();
  const store = useStorePriceAlerts();
  const m = $api.useMutation('delete', '/api/v1/price-alerts/{alert_id}', { onSuccess: store, scope: PRICE_ALERT_WRITES });
  return {
    ...m,
    remove: (id: number) =>
      deviceId && m.mutate({ params: { path: { alert_id: id }, header: { 'X-Device-Id': deviceId } } }),
  };
}

export function useDigest() {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/digest',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: !!deviceId, staleTime: 5 * 60_000, refetchInterval: 15 * 60_000, refetchOnWindowFocus: true },
  );
}

/** Weighty news and disclosures of the followed and held assets (last 24 hours). */
export function useBreakingNews() {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/news/breaking',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: !!deviceId, staleTime: 2 * 60_000, refetchInterval: 5 * 60_000, refetchOnWindowFocus: true },
  );
}

/** Daily news summary of the watchlist; the server caches it, so opening it again is cheap. */
export function useWatchlistSummary(enabled: boolean) {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/news/watchlist-daily-summary',
    { params: { header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: enabled && !!deviceId, staleTime: 60_000, refetchOnMount: 'always' },
  );
}

/** The current lists as a text that `parseBackup` reads again; always loaded fresh. */
export function useExportBackup(use: (text: string) => Promise<unknown>) {
  const deviceId = useDeviceId();
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await fetchClient.GET('/api/v1/backup', {
        params: { header: { 'X-Device-Id': deviceId ?? '' } },
      });
      if (error || !data) throw error ?? new Error('empty response');
      await use(writeBackup(data));
      return data;
    },
  });
}

export function useRestoreBackup() {
  const deviceId = useDeviceId();
  const qc = useQueryClient();
  const m = $api.useMutation('post', '/api/v1/backup/restore', {
    onSuccess: () =>
      Promise.all([WATCHLIST_KEY, PORTFOLIO_KEY, PERFORMANCE_KEY, TRANSACTIONS_KEY, RADAR_KEY].map((queryKey) => qc.invalidateQueries({ queryKey }))),
  });
  return {
    ...m,
    restore: (backup: Backup) => deviceId && m.mutate({ body: backup, params: { header: { 'X-Device-Id': deviceId } } }),
  };
}

type RadarFilter = { setup?: RadarSetup; symbol?: string; mine?: boolean; min_priority?: 'high' };

/** The server rescans every 15 min while markets are open. */
export function useRadar(filter: RadarFilter = {}) {
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/radar',
    { params: { header: { 'X-Device-Id': deviceId ?? '' }, query: filter } },
    {
      enabled: !!deviceId,
      staleTime: 60_000,
      refetchInterval: 5 * 60_000,
      refetchOnWindowFocus: true,
      // Switching a filter keeps the list on screen; another asset must not show this one's signal.
      placeholderData: filter.symbol ? undefined : keepPreviousData,
    },
  );
}

/** "Sinyal Karnesi": recomputed once a night. */
export function useRadarPerformance() {
  return $api.useQuery('get', '/api/v1/radar/performance', {}, { staleTime: 30 * 60_000, refetchOnWindowFocus: true });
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

/** Minute bars move while the session is open; otherwise a look every five minutes finds the next one. */
function refetchEvery(data: PriceSeries | undefined, poll: boolean): number | false {
  if (!poll || !data) return false;
  if (data.intraday) return data.intraday.session_open ? LIVE_MS : 5 * LIVE_MS;
  return data.provenance.is_realtime ? LIVE_MS : false;
}

/** The bars of the last range stay on screen while the next ones load (`poll` off: no live updates). */
export function usePrices(
  symbol: string,
  range: PriceRange,
  interval: PriceInterval = '1d',
  { enabled = true, poll = true }: { enabled?: boolean; poll?: boolean } = {},
) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/prices',
    { params: { path: { symbol }, query: { interval, range } } },
    {
      enabled,
      staleTime: (q) => refetchEvery(q.state.data, true) || 5 * LIVE_MS,
      refetchInterval: (q) => refetchEvery(q.state.data, poll),
      // Another asset must not show this one's prices.
      placeholderData: (previous) => (previous?.symbol === symbol ? previous : undefined),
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

/** BIST only. The figures change once a day. */
export function useFundamentals(symbol: string) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/fundamentals',
    { params: { path: { symbol } } },
    { staleTime: 60 * 60_000 },
  );
}

/** TEFAS only: founder, risk value, size and asset allocation. */
export function useFundProfile(symbol: string) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/fund-profile',
    { params: { path: { symbol } } },
    { staleTime: 60 * 60_000 },
  );
}

/** TEFAS only: returns next to USD/TRY and BIST 100. The server already waits for slow sources. */
export function useFundBenchmark(symbol: string) {
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/fund-benchmark',
    { params: { path: { symbol } } },
    { staleTime: 60 * 60_000 },
  );
}

/** Runs the live analysis (10–30 s on a cold cache, then stored and reused for 30 min server-side). */
export function useAnalysis(symbol: string, enabled: boolean) {
  // The device id decides whose daily AI limit a new report counts against.
  const deviceId = useDeviceId();
  return $api.useQuery(
    'get',
    '/api/v1/assets/{symbol}/analysis',
    { params: { path: { symbol }, query: { horizon: 'short' }, header: { 'X-Device-Id': deviceId ?? '' } } },
    { enabled: enabled && !!deviceId, staleTime: 30 * 60_000, retry: 0 },
  );
}

export type NewsKind = 'all' | 'news' | 'kap_disclosure';

/** Market news, or with `mine` only the news and disclosures of the open positions. */
export function useNewsFeed(kind: NewsKind, mine = false) {
  const deviceId = useDeviceId();
  return useInfiniteQuery({
    queryKey: ['news-feed', kind, mine ? deviceId : null],
    initialPageParam: null as string | null,
    enabled: !mine || !!deviceId,
    queryFn: async ({ pageParam, signal }) => {
      const query = { limit: 30, cursor: pageParam, kind: kind === 'all' ? undefined : [kind] };
      const { data, error } = mine
        ? await fetchClient.GET('/api/v1/news/portfolio', { params: { query, header: { 'X-Device-Id': deviceId ?? '' } }, signal })
        : await fetchClient.GET('/api/v1/news/feed', { params: { query }, signal });
      if (error || !data) throw error ?? new Error('empty response');
      return data;
    },
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 2 * 60_000,
  });
}

/** Exchange rates and metals; the server asks its sources at most once a minute. */
export function useFxRates() {
  return $api.useQuery('get', '/api/v1/fx/rates', {}, { staleTime: 30_000, refetchInterval: LIVE_MS });
}

export type DirectoryCategory = 'stocks' | 'funds' | 'leveraged' | 'fx';
export type DirectoryMarket = 'bist' | 'us';
export type TrendFilter = 'all' | 'bullish' | 'sideways' | 'bearish';
const DIRECTORY_PAGE = 25;
/** Right after a start the server is still loading prices: the list asks again a few times. */
const DIRECTORY_POLL_MS = 4_000;
const DIRECTORY_POLLS = 8;

export function useDirectory({ category, market, trend, q }: { category: DirectoryCategory; market?: DirectoryMarket; trend: TrendFilter; q: string }) {
  return useInfiniteQuery({
    queryKey: ['directory', category, market ?? 'all', trend, q],
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) => {
      const { data, error } = await fetchClient.GET('/api/v1/assets/directory', {
        params: { query: { category, market, trend, q: q || undefined, page: pageParam, page_size: DIRECTORY_PAGE } },
        signal,
      });
      if (error || !data) throw error ?? new Error('empty response');
      return data;
    },
    getNextPageParam: (page) => (page.has_next ? page.page + 1 : undefined),
    staleTime: 2 * 60_000,
    refetchInterval: ({ state }) => {
      const pages = state.data?.pages;
      if (!pages || state.dataUpdateCount > pages.length + DIRECTORY_POLLS) return false;
      const last = pages[pages.length - 1];
      const loading = pages.some((p) => p.items.some((i) => i.state === 'pending'));
      const scanning = trend !== 'all' && !!last && last.coverage.known < last.coverage.total;
      return loading || scanning ? DIRECTORY_POLL_MS : false;
    },
  });
}
