import { tx } from '@/i18n';
import { calendarDay, quantity } from '@/lib/format';

/** Turns any API or network error into plain words in the app language (no status codes, URLs or server text). */

export type Problem = {
  title: string;
  message: string;
};

export class TimeoutError extends Error {
  override name = 'TimeoutError';
}

/** The account's session is over: the portal asks to sign in again. */
export class SessionEndedError extends Error {
  override name = 'SessionEndedError';
}

/** The server could not be reached at all. */
export class NetworkError extends Error {
  override name = 'NetworkError';
}

/** A problem in both languages; built when shown, so it follows a language change. */
const p = (trTitle: string, trMessage: string, enTitle: string, enMessage: string): Problem => ({
  title: tx(trTitle, enTitle),
  message: tx(trMessage, enMessage),
});

const OFFLINE = () =>
  p(
    'Sunucuya ulaşılamıyor',
    'İnternet bağlantınızı kontrol edin. Bağlantınız varsa hizmet geçici olarak kapalı olabilir.',
    'Cannot reach the server',
    'Check your internet connection. If you are online, the service may be down for a while.',
  );
const SLOW = () =>
  p('Yanıt gecikiyor', 'Sunucu beklenenden geç yanıt veriyor. Biraz sonra tekrar deneyin.', 'Slow response', 'The server is answering more slowly than expected. Try again in a moment.');
const UNKNOWN = () =>
  p('Bir sorun oluştu', 'Beklenmeyen bir sorun çıktı. Biraz sonra tekrar deneyin.', 'Something went wrong', 'An unexpected problem occurred. Try again in a moment.');
const SIGNED_OUT = () =>
  p('Oturumunuz sona erdi', 'Hesabınızdaki verileri görmek için yeniden giriş yapın.', 'Your session has ended', 'Sign in again to see the data in your account.');

const BY_CODE: Record<string, () => Problem> = {
  UNAUTHORIZED: SIGNED_OUT,
  INVALID_CREDENTIALS: () => p('Giriş yapılamadı', 'E-posta veya şifre hatalı.', 'Could not sign in', 'The email or password is wrong.'),
  EMAIL_TAKEN: () =>
    p('Bu e-posta kayıtlı', 'Bu adresle bir hesap var. Giriş Yap sekmesinden devam edin.', 'This email is registered', 'An account with this address exists. Continue on the Sign In tab.'),
  SYMBOL_NOT_FOUND: () => p('Veri bulunamadı', 'Bu sembol için fiyat verisi bulunamadı.', 'No data found', 'No price data was found for this symbol.'),
  MARKET_NOT_SUPPORTED: () =>
    p('Desteklenmiyor', 'Bu piyasa için istenen veri henüz sunulmuyor.', 'Not supported', 'This data is not available for this market yet.'),
  INVALID_SYMBOL: () => p('Geçersiz sembol', 'Sembolü kontrol edip tekrar deneyin.', 'Invalid symbol', 'Check the symbol and try again.'),
  VALIDATION_ERROR: () => p('İstek kabul edilmedi', 'Bu işlem şu an yapılamıyor.', 'Request not accepted', 'This cannot be done right now.'),
  RATE_LIMITED: () =>
    p(
      'Veri kaynağı yoğun',
      'Piyasa verisi sağlayıcısı şu an çok meşgul. Biraz sonra tekrar deneyin.',
      'Data source busy',
      'The market data provider is very busy right now. Try again in a moment.',
    ),
  TOO_MANY_REQUESTS: () =>
    p(
      'Çok fazla istek',
      'Kısa sürede çok fazla istek gönderildi. Bir dakika sonra tekrar deneyin.',
      'Too many requests',
      'Too many requests in a short time. Try again in a minute.',
    ),
  PROVIDER_UNAVAILABLE: () =>
    p(
      'Veri kaynağı yanıt vermiyor',
      'Piyasa verisi şu an alınamıyor. Biraz sonra tekrar deneyin.',
      'Data source not responding',
      'Market data cannot be loaded right now. Try again in a moment.',
    ),
};

const BY_REASON: Record<string, () => Problem> = {
  weak_password: () =>
    p('Şifre yeterince güçlü değil', 'Şifre, aşağıdaki kuralların hepsini sağlamalıdır.', 'Password not strong enough', 'The password must meet all of the rules below.'),
  no_position: () =>
    p('Pozisyon yok', 'Temettü eklemek için önce bu varlıkta bir alış kaydedin.', 'No position', 'Record a buy of this asset before adding a dividend.'),
  future_date: () => p('Tarih gelecekte', 'Bugün veya daha eski bir tarih girin.', 'Date in the future', 'Enter today or an earlier date.'),
  not_latest: () => p('Geri alınamadı', 'Yalnızca son alış veya satış geri alınabilir.', 'Could not undo', 'Only the latest buy or sell can be undone.'),
  position_changed: () =>
    p('Geri alınamadı', 'Pozisyon bu işlemden sonra elle düzenlenmiş.', 'Could not undo', 'The position was edited by hand after this transaction.'),
  log_full: () => p('İşlem günlüğü dolu', 'Yeni işlem eklenemiyor.', 'Transaction log full', 'No more transactions can be added.'),
  invalid_transaction: () =>
    p('Yedek geçersiz', 'İşlem kayıtlarından biri tutarsız. Hiçbir kayıt değiştirilmedi.', 'Invalid backup', 'One of the transactions is inconsistent. Nothing was changed.'),
  quantity_limit: () => p('Adet çok büyük', 'Toplam adet izin verilen sınırı aşıyor.', 'Quantity too large', 'The total quantity is above the allowed limit.'),
};

/** Code of the API's error envelope; null for network problems. */
export function errorCode(error: unknown): string | null {
  const code = (error as { error?: { code?: unknown } } | null | undefined)?.error?.code;
  return typeof code === 'string' ? code : null;
}

export function describeError(error: unknown): Problem {
  if (error && typeof error === 'object' && 'error' in error) {
    const body = (error as { error?: { code?: unknown; details?: unknown } }).error;
    const details = body?.details as
      | { max_items?: unknown; list?: unknown; reason?: unknown; current_value?: unknown; symbols?: unknown; available?: unknown; last_date?: unknown; retry_after_seconds?: unknown }
      | null
      | undefined;
    const max = details?.max_items;
    if (typeof max === 'number') {
      if (details?.list === 'price_alerts')
        return p('Alarm sınırı', `En fazla ${max} alarm bekleyebilir. Birini silip tekrar deneyin.`, 'Alert limit', `At most ${max} alerts can wait. Delete one and try again.`);
      if (details?.list === 'transactions')
        return p('İşlem günlüğü sınırı', `Günlükte en fazla ${max} işlem olabilir. Hiçbir kayıt değiştirilmedi.`, 'Transaction log limit', `The log holds at most ${max} transactions. Nothing was changed.`);
      return details?.list === 'portfolio'
        ? p('Portföy dolu', `Portföye en fazla ${max} varlık eklenebilir.`, 'Portfolio full', `At most ${max} assets can be added to the portfolio.`)
        : p('Liste dolu', `Takip listesine en fazla ${max} varlık eklenebilir.`, 'Watchlist full', `At most ${max} assets can be added to the watchlist.`);
    }
    if (typeof details?.retry_after_seconds === 'number' && details.retry_after_seconds > 90) {
      const minutes = Math.ceil(details.retry_after_seconds / 60);
      return p(
        'Çok fazla deneme',
        `Güvenlik için kısa bir ara verildi. Yaklaşık ${minutes} dakika sonra tekrar deneyin.`,
        'Too many attempts',
        `A short pause for security. Try again in about ${minutes} minutes.`,
      );
    }
    if (details?.reason === 'already_met') {
      const value = typeof details.current_value === 'number' ? quantity(details.current_value) : null;
      return p(
        'Koşul şu an zaten sağlanıyor',
        `Başka bir eşik girin.${value ? ` Şu anki değer ${value}.` : ''}`,
        'Condition already met',
        `Enter another threshold.${value ? ` The current value is ${value}.` : ''}`,
      );
    }
    if (details?.reason === 'no_data') {
      return p('Yeterli veri yok', 'Bu varlık için bu alarm şu an kurulamıyor.', 'Not enough data', 'This alert cannot be set for this asset right now.');
    }
    if (details?.reason === 'insufficient_quantity') {
      const held = typeof details.available === 'number' && details.available > 0 ? quantity(details.available) : null;
      return p(
        'Bu kadar adet yok',
        `Satış adedi elinizdekinden fazla olamaz.${held ? ` Elinizde ${held} adet var.` : ''}`,
        'Not enough units',
        `You cannot sell more than you hold.${held ? ` You hold ${held}.` : ''}`,
      );
    }
    if (details?.reason === 'out_of_order') {
      const last = typeof details.last_date === 'string' ? calendarDay(details.last_date) : null;
      return p(
        'Tarih sırası',
        `Alış ve satışlar tarih sırasıyla girilir.${last ? ` Son işlem tarihi ${last}.` : ''}`,
        'Date order',
        `Buys and sells are entered in date order.${last ? ` The latest transaction is dated ${last}.` : ''}`,
      );
    }
    if (typeof details?.reason === 'string' && BY_REASON[details.reason]) return (BY_REASON[details.reason] ?? UNKNOWN)();
    if (Array.isArray(details?.symbols)) {
      const list = details.symbols.slice(0, 5).join(', ');
      return p('Yedekte geçersiz sembol var', `${list}. Hiçbir kayıt değiştirilmedi.`, 'Invalid symbols in the backup', `${list}. Nothing was changed.`);
    }
    if (details?.reason === 'duplicate_position') {
      return p('Yedek geçersiz', 'Aynı varlık portföyde iki kez geçiyor. Hiçbir kayıt değiştirilmedi.', 'Invalid backup', 'The same asset appears twice in the portfolio. Nothing was changed.');
    }
    return ((typeof body?.code === 'string' && BY_CODE[body.code]) || UNKNOWN)();
  }
  if (error instanceof SessionEndedError) return SIGNED_OUT();
  if (error instanceof TimeoutError) return SLOW();
  if (error instanceof NetworkError) return OFFLINE();
  return UNKNOWN();
}
