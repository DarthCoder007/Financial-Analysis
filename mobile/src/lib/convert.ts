import type { FxRateItem } from '@/api/client';
import { tx } from '@/i18n';

/** What the converter knows; metals by the gram. */
export type Unit = 'TRY' | 'USD' | 'EUR' | 'GBP' | 'CHF' | 'GOLD' | 'SILVER';

export const UNITS: readonly { value: Unit; label: string }[] = [
  {
    value: 'TRY',
    get label() {
      return tx('TL', 'TRY');
    },
  },
  { value: 'USD', label: 'USD' },
  { value: 'EUR', label: 'EUR' },
  { value: 'GBP', label: 'GBP' },
  { value: 'CHF', label: 'CHF' },
  {
    value: 'GOLD',
    get label() {
      return tx('gr altın', 'g gold');
    },
  },
  {
    value: 'SILVER',
    get label() {
      return tx('gr gümüş', 'g silver');
    },
  },
];

const CODE: Record<Exclude<Unit, 'TRY'>, FxRateItem['code']> = {
  USD: 'USDTRY',
  EUR: 'EURTRY',
  GBP: 'GBPTRY',
  CHF: 'CHFTRY',
  GOLD: 'GRAMTRY',
  SILVER: 'SILVERTRY',
};

/** TRY for one unit; a rate that is not available is missing. */
export function unitPrices(items: readonly FxRateItem[]): Partial<Record<Unit, number>> {
  const found: Partial<Record<Unit, number>> = { TRY: 1 };
  for (const [unit, code] of Object.entries(CODE) as [Exclude<Unit, 'TRY'>, FxRateItem['code']][]) {
    const value = items.find((i) => i.code === code)?.value;
    if (value) found[unit] = value;
  }
  return found;
}

export function convert(amount: number, from: Unit, to: Unit, prices: Partial<Record<Unit, number>>): number | null {
  const a = prices[from];
  const b = prices[to];
  return a && b ? (amount * a) / b : null;
}
