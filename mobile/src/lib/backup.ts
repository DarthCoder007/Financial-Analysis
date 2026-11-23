import type { Backup } from '@/api/client';

const FORMAT = 'finance-app-backup';
const VERSION = 1;

type Parsed = { ok: true; backup: Backup } | { ok: false; message: string };

const bad = (message: string): Parsed => ({ ok: false, message });

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * Reads pasted text. Messengers add greetings around it and turn quotes into typographic ones, so
 * only the outermost braces count. The server checks symbols and amounts again.
 */
export function parseBackup(text: string): Parsed {
  const start = text.indexOf('{');
  const end = text.lastIndexOf('}');
  if (start < 0 || end < start) return bad('Bu metin bir yedek değil.');
  let data: unknown;
  try {
    data = JSON.parse(text.slice(start, end + 1).replace(/[“”„]/g, '"').replace(/ /g, ' '));
  } catch {
    return bad('Yedek okunamadı. Metnin tamamını kopyaladığınızdan emin olun.');
  }
  if (!isRecord(data) || data.format !== FORMAT) return bad('Bu metin bu uygulamanın yedeği değil.');
  if (data.version !== VERSION) return bad('Bu yedek, uygulamanın başka bir sürümüyle oluşturulmuş.');
  const { exported_at, watchlist, positions } = data;
  if (typeof exported_at !== 'string' || !Array.isArray(watchlist) || !Array.isArray(positions)) {
    return bad('Yedek eksik görünüyor.');
  }
  const rows: Backup['positions'] = [];
  for (const p of positions as unknown[]) {
    if (
      !isRecord(p) ||
      typeof p.symbol !== 'string' ||
      typeof p.quantity !== 'number' ||
      typeof p.average_cost !== 'number'
    ) {
      return bad('Yedekteki portföy kayıtları okunamadı.');
    }
    rows.push({ symbol: p.symbol, quantity: p.quantity, average_cost: p.average_cost });
  }
  if (!watchlist.every((s): s is string => typeof s === 'string')) {
    return bad('Yedekteki takip listesi okunamadı.');
  }
  return { ok: true, backup: { format: FORMAT, version: VERSION, exported_at, watchlist, positions: rows } };
}
