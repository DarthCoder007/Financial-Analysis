/** Turkish number/date formatting, implemented by hand so it is identical on Hermes and web. */

export function nf(value: number | null | undefined, decimals: number): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const [int = '0', frac] = Math.abs(value).toFixed(decimals).split('.');
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const sign = value < 0 && Number(Math.abs(value).toFixed(decimals)) !== 0 ? '−' : '';
  return sign + grouped + (frac ? `,${frac}` : '');
}

/** Stocks: 2 decimals (4 below 1,00); TEFAS NAVs keep their 6-decimal precision. */
export function priceDecimals(market: string, value: number): number {
  if (market === 'TEFAS') return 6;
  return Math.abs(value) < 1 ? 4 : 2;
}

export function money(value: number | null | undefined, currency: string | null, market: string) {
  if (value === null || value === undefined) return '—';
  const s = nf(value, priceDecimals(market, value));
  if (currency === 'USD') return `$${s}`;
  if (currency === 'TRY') return `${s} ₺`;
  return currency ? `${s} ${currency}` : s;
}

/** 0.0123 -> "+%1,23" (Turkish puts % before the number). */
export function pct(ratio: number | null | undefined, decimals = 2): string {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return '—';
  const v = ratio * 100;
  const sign = v > 0 ? '+' : v < 0 ? '−' : '';
  return `${sign}%${nf(Math.abs(v), decimals)}`;
}

export function signed(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined) return '—';
  return (value > 0 ? '+' : '') + nf(value, decimals);
}

export function relativeTime(iso: string, now = Date.now()): string {
  const minutes = (now - Date.parse(iso)) / 60_000;
  if (minutes < 1) return 'şimdi';
  if (minutes < 60) return `${Math.floor(minutes)} dk önce`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} sa önce`;
  if (minutes < 7 * 1440) return `${Math.floor(minutes / 1440)} gün önce`;
  return shortDate(iso);
}

const pad2 = (n: number) => String(n).padStart(2, '0');

export function shortDate(iso: string): string {
  const d = new Date(iso);
  return `${pad2(d.getDate())}.${pad2(d.getMonth() + 1)}.${d.getFullYear()}`;
}

/** "14:05" */
export function clockTime(ms: number): string {
  const d = new Date(ms);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

const LEGAL_SUFFIX =
  /\s+(anonim\s+(şirketi|sirketi|ortaklığı|ortakligi)|a\.?\s?ş\.?|a\.?\s?s\.?|a\.?\s?o\.?|t\.?\s?a\.?\s?ş\.?|inc\.?|corporation|corp\.?)$/iu;

/** "TÜRK HAVA YOLLARI A.O." -> "Türk Hava Yolları"; mixed-case names are kept. */
export function displayName(name: string | null | undefined, fallback: string): string {
  if (!name) return fallback;
  let n = name.trim();
  const letters = n.replace(/[^A-Za-zÇĞİÖŞÜçğıöşü]/g, '');
  const upper = letters.replace(/[^A-ZÇĞİÖŞÜ]/g, '').length;
  if (letters.length > 0 && upper / letters.length > 0.8) {
    n = n
      .toLocaleLowerCase('tr-TR')
      .replace(/(^|[\s(/-])(\p{L})/gu, (_m, pre: string, ch: string) => pre + ch.toLocaleUpperCase('tr-TR'));
  }
  for (let i = 0; i < 2; i += 1) n = n.replace(LEGAL_SUFFIX, '');
  return n.trim() || fallback;
}

export function codeOf(symbol: string): string {
  return symbol.split(':')[1] ?? symbol;
}

export function marketOf(symbol: string): string {
  return symbol.split(':')[0] ?? '';
}
