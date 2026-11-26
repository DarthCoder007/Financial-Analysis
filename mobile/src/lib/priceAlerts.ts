import type { PriceAlert, PriceAlertKind } from '@/api/client';
import { tx } from '@/i18n';

import { money, nf } from './format';

export const RSI_MIN = 1;
export const RSI_MAX = 99;

export function isRsi(kind: PriceAlertKind): boolean {
  return kind === 'rsi_above' || kind === 'rsi_below';
}

export function alertValue(a: Pick<PriceAlert, 'kind' | 'currency' | 'market'>, value: number): string {
  return isRsi(a.kind) ? nf(value, Number.isInteger(value) ? 0 : 1) : money(value, a.currency, a.market);
}

/** "Fiyat 320,00 ₺ veya üstü" */
export function conditionText(a: Pick<PriceAlert, 'kind' | 'currency' | 'market' | 'threshold'>): string {
  const side = a.kind === 'price_above' || a.kind === 'rsi_above' ? tx('veya üstü', 'or above') : tx('veya altı', 'or below');
  return `${isRsi(a.kind) ? 'RSI' : tx('Fiyat', 'Price')} ${alertValue(a, a.threshold)} ${side}`;
}
