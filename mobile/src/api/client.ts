import { QueryClient } from '@tanstack/react-query';
import createFetchClient from 'openapi-fetch';
import createClient from 'openapi-react-query';

import { API_BASE_URL, API_IS_LOOPBACK_ON_DEVICE } from './config';
import type { components, paths } from './schema';

/** Generated from docs/openapi.json (`npm run gen:api`). Never edit schema.d.ts by hand. */
export type Schemas = components['schemas'];
export type WatchlistEntry = Schemas['WatchlistEntry'];
export type Watchlist = Schemas['Watchlist'];
export type NewsItem = Schemas['NewsItem'];
export type AnalysisReport = Schemas['AnalysisReport'];
export type PriceSeries = Schemas['PriceSeries'];
export type AssetSearchItem = Schemas['AssetSearchItem'];
export type PriceRange = Schemas['Range'];
export type PriceInterval = Schemas['Interval'];

export const fetchClient = createFetchClient<paths>({ baseUrl: API_BASE_URL });
export const $api = createClient(fetchClient);

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false },
  },
});

/** User-facing Turkish message for an API/network error. */
export function errorMessage(error: unknown): string {
  if (error && typeof error === 'object' && 'error' in error) {
    const body = (error as { error?: { message?: unknown; code?: unknown } }).error;
    if (body?.code === 'SYMBOL_NOT_FOUND') return 'Bu sembol için fiyat verisi bulunamadı.';
    if (body?.code === 'RATE_LIMITED') return 'Veri sağlayıcı yoğun; biraz sonra tekrar deneyin.';
    if (body?.code === 'PROVIDER_UNAVAILABLE') return 'Veri sağlayıcıya şu an ulaşılamıyor.';
    if (typeof body?.message === 'string') return body.message;
  }
  // Web throws TypeError, Expo's native fetch throws FetchError for connection failures.
  if (error instanceof Error && (error instanceof TypeError || /fetch|network/i.test(`${error.name} ${error.message}`))) {
    return API_IS_LOOPBACK_ON_DEVICE
      ? 'Telefon bilgisayarın adresini bulamadı. Expo sunucusunu LAN modunda başlatın.'
      : `Sunucuya ulaşılamadı (${API_BASE_URL}).`;
  }
  return 'Beklenmeyen bir hata oluştu.';
}
