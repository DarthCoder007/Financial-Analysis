import { getLang, separators, tx } from '@/i18n';

/**
 * Number/date formatting in the app language, implemented by hand so it is identical on Hermes and web.
 * Turkish: 1.250,50 ₺ · %5,23 · 454,0 milyar ₺. English: ₺1,250.50 · $1,250.50 · 5.23% · ₺454.0 billion.
 */

export function nf(value: number | null | undefined, decimals: number): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const { group, decimal } = separators();
  const [int = '0', frac] = Math.abs(value).toFixed(decimals).split('.');
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, group);
  const sign = value < 0 && Number(Math.abs(value).toFixed(decimals)) !== 0 ? '−' : '';
  return sign + grouped + (frac ? `${decimal}${frac}` : '');
}

/** "1.250,50 ₺" in Turkish, "₺1,250.50" in English; dollars always lead. */
function withCurrency(s: string, currency: string): string {
  if (currency === 'USD') return `$${s}`;
  if (currency === 'TRY') return getLang() === 'tr' ? `${s} ₺` : `₺${s}`;
  return `${s} ${currency}`;
}

/** Stocks: 2 decimals (4 below 1,00); TEFAS NAVs keep their 6-decimal precision. */
export function priceDecimals(market: string, value: number): number {
  if (market === 'TEFAS') return 6;
  return Math.abs(value) < 1 ? 4 : 2;
}

export function money(value: number | null | undefined, currency: string | null, market: string) {
  if (value === null || value === undefined) return '—';
  const s = nf(value, priceDecimals(market, value));
  return currency ? withCurrency(s, currency) : s;
}

/** Amount of money (a total, not a unit price): always two decimals. */
export function amount(value: number | null | undefined, currency: string, decimals = 2): string {
  if (value === null || value === undefined) return '—';
  const s = nf(Math.abs(value), decimals);
  const sign = value < 0 && /[1-9]/.test(s) ? '−' : '';
  return sign + withCurrency(s, currency);
}

/** Like `amount`, with "+" for a gain. */
export function signedAmount(value: number | null | undefined, currency: string): string {
  const s = amount(value, currency);
  return value && value > 0 ? `+${s}` : s;
}

const LARGE = [
  [1e12, 2, 'trilyon', 'trillion'],
  [1e9, 1, 'milyar', 'billion'],
  [1e6, 1, 'milyon', 'million'],
] as const;

/** Market value: "454,0 milyar ₺" / "₺454.0 billion". */
export function compactAmount(value: number, currency: string): string {
  // Decided after rounding: 999,96 billion is "1,00 trilyon".
  const unit = LARGE.find(([size]) => value >= size * 0.99995);
  if (!unit) return amount(value, currency, 0);
  const s = `${nf(value / unit[0], unit[1])} ${tx(unit[2], unit[3])}`;
  if (currency === 'USD') return `$${s}`;
  if (currency === 'TRY') return getLang() === 'tr' ? `${s} ₺` : `₺${s}`;
  return `${s} ${currency}`;
}

const VOLUME = [
  [1e9, 'Mr', 'B', 'milyar', 'billion'],
  [1e6, 'M', 'M', 'milyon', 'million'],
  [1e3, 'K', 'K', 'bin', 'thousand'],
] as const;

/**
 * Traded volume on an axis or tooltip: "450K", "1,2M", "3,4Mr" in Turkish ("B" would read as "bin"), "3.4B" in English.
 * One decimal below 100 of a unit; the unit is chosen after rounding.
 */
export function shortVolume(value: number | null | undefined, words = false): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const v = Math.abs(value);
  const zero = `${separators().decimal}0`;
  for (const [size, shortTr, shortEn, longTr, longEn] of VOLUME) {
    const scaled = v / size;
    const decimals = scaled < 99.95 ? 1 : 0;
    if (Number(scaled.toFixed(decimals)) >= 1) {
      const raw = nf(scaled, decimals);
      const n = raw.endsWith(zero) ? raw.slice(0, -zero.length) : raw;
      return words ? `${n} ${tx(longTr, longEn)}` : `${n}${tx(shortTr, shortEn)}`;
    }
  }
  return nf(v, 0);
}

/** Average cost per unit: the decimals that were typed, at least two. */
export function unitCost(value: number, currency: string): string {
  return amount(value, currency, Math.max(2, decimalsOf(value)));
}

function decimalsOf(value: number): number {
  return value.toFixed(8).replace(/\.?0+$/, '').split('.')[1]?.length ?? 0;
}

/** Number of shares without padding zeros: "1.250", "2,5". */
export function quantity(value: number): string {
  return nf(value, decimalsOf(value));
}

/** Text of a number field: "1250,5" in Turkish, "1250.5" in English (no grouping, easy to edit). */
export function editable(value: number): string {
  return value.toFixed(8).replace(/\.?0+$/, '').replace('.', separators().decimal);
}

/**
 * Number typed by a person, or null. With both signs the last one is the decimal sign. Turkish: a comma is decimal, and
 * a lone dot is too unless exactly three digits follow it ("1.250" = 1250; a keypad may only have a dot). English: a dot
 * is decimal; a comma followed by groups of three digits is grouping ("1,250" = 1250).
 */
export function parseDecimal(text: string): number | null {
  let s = text.replace(/[\s₺$]/g, '');
  const comma = s.lastIndexOf(',');
  const dot = s.lastIndexOf('.');
  const tr = getLang() === 'tr';
  if (comma >= 0 && dot >= 0) s = comma > dot ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '');
  else if (comma >= 0) s = !tr && /^[1-9]\d{0,2}(,\d{3})+$/.test(s) ? s.replace(/,/g, '') : s.replace(',', '.');
  else if (tr && /^[1-9]\d{0,2}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, '');
  return /^(\d+\.?\d*|\.\d+)$/.test(s) ? Number(s) : null;
}

/** 0.0123 -> "+%1,23" in Turkish (the % comes first), "+1.23%" in English. */
export function pct(ratio: number | null | undefined, decimals = 2): string {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return '—';
  const v = ratio * 100;
  const sign = v > 0 ? '+' : v < 0 ? '−' : '';
  return `${sign}${percent(Math.abs(v), decimals)}`;
}

/** A value already in percent, without a sign: "%42" / "42%". */
export function percent(value: number | null | undefined, decimals = 0): string {
  const n = nf(value, decimals);
  if (n === '—') return n;
  return getLang() === 'tr' ? `%${n}` : `${n}%`;
}

export function signed(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined) return '—';
  return (value > 0 ? '+' : '') + nf(value, decimals);
}

export function relativeTime(iso: string, now = Date.now()): string {
  const minutes = (now - Date.parse(iso)) / 60_000;
  if (minutes < 1) return tx('şimdi', 'now');
  if (minutes < 60) return tx(`${Math.floor(minutes)} dk önce`, `${Math.floor(minutes)} min ago`);
  if (minutes < 1440) return tx(`${Math.floor(minutes / 60)} sa önce`, `${Math.floor(minutes / 60)} h ago`);
  if (minutes < 7 * 1440) return tx(`${Math.floor(minutes / 1440)} gün önce`, `${Math.floor(minutes / 1440)} d ago`);
  return shortDate(iso);
}

const pad2 = (n: number) => String(n).padStart(2, '0');
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "20.11.2026" in Turkish, "20 Nov 2026" in English (day first: no month/day confusion). */
function dayText(day: number, month: number, year?: number): string {
  if (getLang() === 'tr') return `${pad2(day)}.${pad2(month)}${year === undefined ? '' : `.${year}`}`;
  return `${day} ${MONTHS[month - 1] ?? ''}${year === undefined ? '' : ` ${year}`}`;
}

export function shortDate(iso: string): string {
  const d = new Date(iso);
  return dayText(d.getDate(), d.getMonth() + 1, d.getFullYear());
}

/** Calendar day "2026-11-20" -> "20.11.2026" / "20 Nov 2026" (no time zone involved). */
export function calendarDay(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return y && m && d ? dayText(d, m, y) : iso;
}

/** Today in Turkey, "2026-11-24": the server dates transactions the same way. */
export function turkishToday(): string {
  return turkish(new Date().toISOString()).toISOString().slice(0, 10);
}

/** A day as typed in a date field, "24.11.2026" in both languages (what `parseDay` reads back). */
export function editableDay(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return y && m && d ? `${pad2(d)}.${pad2(m)}.${y}` : iso;
}

/** "24.11.2026" (also with "/" or "-") -> "2026-11-24", or null when there is no such day. */
export function parseDay(text: string): string | null {
  const m = /^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$/.exec(text.trim());
  if (!m) return null;
  const iso = `${m[3]}-${pad2(Number(m[2]))}-${pad2(Number(m[1]))}`;
  const d = new Date(`${iso}T00:00:00Z`);
  return Number.isFinite(d.getTime()) && d.toISOString().startsWith(iso) && Number(m[3]) >= 1970 ? iso : null;
}

/** Financial period "2026-09" -> "9/2026" */
export function period(value: string): string {
  const [year, month] = value.split('-');
  return `${Number(month)}/${year}`;
}

/** "14:05" */
export function clockTime(ms: number): string {
  const d = new Date(ms);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/** Session times are shown in Turkish time (UTC+3 all year) on every phone. */
const turkish = (iso: string) => new Date(Date.parse(iso) + 3 * 3_600_000);

/** Bar of a session: "14:05" */
export function sessionTime(iso: string): string {
  const d = turkish(iso);
  return `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`;
}

/** "20.11 14:00" / "20 Nov 14:00" */
export function sessionDayTime(iso: string): string {
  const d = turkish(iso);
  return `${dayText(d.getUTCDate(), d.getUTCMonth() + 1)} ${sessionTime(iso)}`;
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
