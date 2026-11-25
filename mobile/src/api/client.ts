import { QueryClient } from '@tanstack/react-query';
import createFetchClient from 'openapi-fetch';
import createClient from 'openapi-react-query';

import { NetworkError, TimeoutError } from './errors';
import type { components, paths } from './schema';
import { serverUrl } from './server';

/** Generated from docs/openapi.json (`npm run gen:api`). Never edit schema.d.ts by hand. */
export type Schemas = components['schemas'];
export type WatchlistEntry = Schemas['WatchlistEntry'];
export type KapAlert = Schemas['WatchlistKapAlert'];
export type Watchlist = Schemas['Watchlist'];
export type TechnicalStatus = Schemas['TechnicalStatus'];
export type NewsItem = Schemas['NewsItem'];
export type AnalysisReport = Schemas['AnalysisReport'];
export type MarketRegime = Schemas['MarketRegime'];
export type TimeframeAlignment = Schemas['TimeframeAlignmentInfo'];
export type ChartStructure = Schemas['ChartStructureInfo'];
export type ReportCatalyst = Schemas['ReportCatalyst'];
export type NewsFlowInfo = Schemas['NewsFlowInfo'];
export type MacroInfo = Schemas['MacroInfo'];
export type PriceSeries = Schemas['PriceSeries'];
export type Provenance = Schemas['DataProvenance'];
export type AssetSearchItem = Schemas['AssetSearchItem'];
export type Portfolio = Schemas['Portfolio'];
export type PortfolioPosition = Schemas['PortfolioPosition'];
export type PortfolioTotal = Schemas['PortfolioTotal'];
export type Transaction = Schemas['Transaction'];
export type TransactionInput = Schemas['TransactionInput'];
export type TransactionKind = Schemas['TransactionKind'];
export type TransactionLog = Schemas['TransactionLog'];
export type FxRate = Schemas['FxRate'];
export type Fundamentals = Schemas['Fundamentals'];
export type FundProfile = Schemas['FundProfile'];
export type BenchmarkPeriod = Schemas['BenchmarkPeriod'];
export type RadarSignal = Schemas['RadarSignal'];
export type RadarPerformance = Schemas['RadarPerformance'];
export type AuditStats = Schemas['AuditStats'];
export type AuditRegime = Schemas['RegimeStats']['regime'];
export type RadarSetup = Schemas['RadarSetup'];
export type RadarTrigger = Schemas['RadarTrigger'];
export type Alert = Schemas['Alert'];
export type PriceAlert = Schemas['PriceAlert'];
export type PriceAlertInput = Schemas['PriceAlertInput'];
export type PriceAlertKind = PriceAlert['kind'];
export type PriceAlertList = Schemas['PriceAlertList'];
export type MorningDigest = Schemas['MorningDigest'];
export type Backup = Schemas['Backup'];
export type BackupTransaction = Schemas['BackupTransaction'];
export type RestoreResult = Schemas['RestoreResult'];
export type RadarDirection = RadarSignal['direction'];
export type PriceRange = Schemas['Range'];
export type PriceInterval = Schemas['Interval'];

/** Above the server's own budgets: 30 s news + up to two LLM calls, and 20 + 12 s for the watchlist. */
const ANALYSIS_TIMEOUT_MS = 180_000;
const TIMEOUT_MS = 45_000;

/** fetch with a deadline that covers the body: a phone that lost the network otherwise waits for
 *  minutes. The request is aborted, so a write that timed out cannot finish later on its own. */
async function fetchWithTimeout(request: Request): Promise<Response> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (request.signal?.aborted) abort();
  request.signal?.addEventListener('abort', abort);
  let expired = false;
  const timer = setTimeout(
    () => {
      expired = true;
      abort();
    },
    request.url.includes('/analysis') ? ANALYSIS_TIMEOUT_MS : TIMEOUT_MS,
  );
  try {
    const response = await fetch(request, { signal: controller.signal });
    const body = await response.text();
    // A 204 must not have a body, not even an empty one.
    return new Response(body || null, { status: response.status, headers: { 'Content-Type': 'application/json' } });
  } catch (error) {
    if (expired) throw new TimeoutError('Request timed out');
    throw request.signal?.aborted ? error : new NetworkError('Request failed', { cause: error });
  } finally {
    clearTimeout(timer);
    request.signal?.removeEventListener('abort', abort);
  }
}

type ApiClient = ReturnType<typeof createFetchClient<paths>>;
const clients = new Map<string, ApiClient>();

function currentClient(): ApiClient {
  const baseUrl = serverUrl();
  let client = clients.get(baseUrl);
  if (!client) {
    client = createFetchClient<paths>({ baseUrl, fetch: fetchWithTimeout });
    clients.set(baseUrl, client);
  }
  return client;
}

/** openapi-fetch fixes its base URL when created, but the user can change the server: every call
 *  looks up the client of the current address. */
export const fetchClient: ApiClient = new Proxy({} as ApiClient, {
  get: (_, method) => Reflect.get(currentClient(), method),
});
export const $api = createClient(fetchClient);

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false },
  },
});
