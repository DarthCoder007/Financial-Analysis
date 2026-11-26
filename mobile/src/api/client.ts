import { QueryClient } from '@tanstack/react-query';
import createClient from 'openapi-react-query';

import type { components } from './schema';
import { serverUrl } from './server';
import { authorizedFetch, onOwnerChange } from './session';
import { type ApiClient, clientPool } from './transport';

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
export type PortfolioPerformance = Schemas['PortfolioPerformance'];
export type PortfolioHealth = Schemas['PortfolioHealth'];
export type HealthShare = Schemas['HealthShare'];
export type HealthWarning = Schemas['HealthWarning'];
export type PerformanceBook = Schemas['PerformanceBook'];
export type PeriodPnl = Schemas['PeriodPnl'];
export type PnlPeriod = Schemas['PnlPeriod'];
export type Transaction = Schemas['Transaction'];
export type TransactionInput = Schemas['TransactionInput'];
export type TransactionKind = Schemas['TransactionKind'];
export type TransactionLog = Schemas['TransactionLog'];
export type FxRate = Schemas['FxRate'];
export type FxRates = Schemas['FxRates'];
export type FxRateItem = Schemas['FxRateItem'];
export type DirectoryItem = Schemas['DirectoryItem'];
export type DirectoryNotice = Schemas['DirectoryNotice'];
export type Trend = Schemas['Trend'];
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
export type BreakingItem = Schemas['BreakingItem'];
export type WatchlistDailySummary = Schemas['WatchlistDailySummary'];
export type Backup = Schemas['Backup'];
export type BackupTransaction = Schemas['BackupTransaction'];
export type RestoreResult = Schemas['RestoreResult'];
export type RadarDirection = RadarSignal['direction'];
export type PriceRange = Schemas['Range'];
export type PriceInterval = Schemas['Interval'];

const clientFor = clientPool(authorizedFetch);

/** openapi-fetch fixes its base URL when created, but the user can change the server: every call
 *  looks up the client of the current address. */
export const fetchClient: ApiClient = new Proxy({} as ApiClient, {
  get: (_, method) => Reflect.get(clientFor(serverUrl()), method),
});
export const $api = createClient(fetchClient);

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false },
  },
});

/** Nothing of the old owner may stay on screen or in the cache. Behind the portal nothing is loaded. */
onOwnerChange((entered) => {
  if (entered) void queryClient.resetQueries();
  else queryClient.getQueryCache().getAll().forEach((query) => query.reset());
});
