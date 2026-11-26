import type { Backup, BackupTransaction, TransactionKind } from '@/api/client';
import { tx } from '@/i18n';

const FORMAT = 'finance-app-backup';
const VERSION = 1;

type Parsed = { ok: true; backup: Backup } | { ok: false; message: string };

const bad = (message: string): Parsed => ({ ok: false, message });

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

const KINDS: readonly string[] = ['buy', 'sell', 'dividend'];
const isText = (v: unknown): v is string => typeof v === 'string';
const isNumberOrMissing = (v: unknown): v is number | null | undefined => v == null || typeof v === 'number';

function readTransaction(v: unknown): BackupTransaction | null {
  if (!isRecord(v)) return null;
  const { symbol, kind, executed_on, currency, created_at, quantity, price, amount, quantity_before, average_cost_before } = v;
  if (!isText(symbol) || !isText(kind) || !KINDS.includes(kind)) return null;
  if (!isText(executed_on) || !isText(currency) || !isText(created_at)) return null;
  if (!isNumberOrMissing(quantity) || !isNumberOrMissing(price) || !isNumberOrMissing(amount)) return null;
  if (!isNumberOrMissing(quantity_before) || !isNumberOrMissing(average_cost_before)) return null;
  return {
    symbol,
    kind: kind as TransactionKind,
    executed_on,
    currency,
    created_at,
    quantity,
    price,
    amount,
    quantity_before,
    average_cost_before,
  };
}

/** Export text. Empty fields are left out: share sheet and clipboard have a size limit. */
export function writeBackup(backup: Backup): string {
  return JSON.stringify(backup, (_, value: unknown) => (value === null ? undefined : value));
}

/**
 * Reads pasted text. Messengers add greetings around it and turn quotes into typographic ones, so
 * only the outermost braces count. The server checks symbols and amounts again.
 */
export function parseBackup(text: string): Parsed {
  const start = text.indexOf('{');
  const end = text.lastIndexOf('}');
  if (start < 0 || end < start) return bad(tx('Bu metin bir yedek değil.', 'This text is not a backup.'));
  let data: unknown;
  try {
    data = JSON.parse(text.slice(start, end + 1).replace(/[“”„]/g, '"').replace(/ /g, ' '));
  } catch {
    return bad(tx('Yedek okunamadı. Metnin tamamını kopyaladığınızdan emin olun.', 'The backup could not be read. Make sure you copied all of the text.'));
  }
  if (!isRecord(data) || data.format !== FORMAT) return bad(tx('Bu metin bu uygulamanın yedeği değil.', 'This text is not a backup of this app.'));
  if (data.version !== VERSION) return bad(tx('Bu yedek, uygulamanın başka bir sürümüyle oluşturulmuş.', 'This backup was made by another version of the app.'));
  // Backups of older versions have no transactions.
  const { exported_at, watchlist, positions, transactions: log = [] } = data;
  if (typeof exported_at !== 'string' || !Array.isArray(watchlist) || !Array.isArray(positions) || !Array.isArray(log)) {
    return bad(tx('Yedek eksik görünüyor.', 'The backup looks incomplete.'));
  }
  const rows: Backup['positions'] = [];
  for (const p of positions as unknown[]) {
    if (
      !isRecord(p) ||
      typeof p.symbol !== 'string' ||
      typeof p.quantity !== 'number' ||
      typeof p.average_cost !== 'number'
    ) {
      return bad(tx('Yedekteki portföy kayıtları okunamadı.', 'The portfolio records in the backup could not be read.'));
    }
    rows.push({ symbol: p.symbol, quantity: p.quantity, average_cost: p.average_cost });
  }
  const transactions: BackupTransaction[] = [];
  for (const entry of log as unknown[]) {
    const read = readTransaction(entry);
    if (!read) return bad(tx('Yedekteki işlem kayıtları okunamadı.', 'The transaction records in the backup could not be read.'));
    transactions.push(read);
  }
  if (!watchlist.every((s): s is string => typeof s === 'string')) {
    return bad(tx('Yedekteki takip listesi okunamadı.', 'The watchlist in the backup could not be read.'));
  }
  return { ok: true, backup: { format: FORMAT, version: VERSION, exported_at, watchlist, positions: rows, transactions } };
}
