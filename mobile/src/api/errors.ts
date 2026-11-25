import { calendarDay, quantity } from '@/lib/format';

/** Turns any API or network error into plain Turkish (no status codes, URLs or server text). */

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

const OFFLINE: Problem = {
  title: 'Sunucuya ulaşılamıyor',
  message: 'İnternet bağlantınızı kontrol edin. Bağlantınız varsa hizmet geçici olarak kapalı olabilir.',
};
const SLOW: Problem = {
  title: 'Yanıt gecikiyor',
  message: 'Sunucu beklenenden geç yanıt veriyor. Biraz sonra tekrar deneyin.',
};
const UNKNOWN: Problem = {
  title: 'Bir sorun oluştu',
  message: 'Beklenmeyen bir sorun çıktı. Biraz sonra tekrar deneyin.',
};

const SIGNED_OUT: Problem = {
  title: 'Oturumunuz sona erdi',
  message: 'Hesabınızdaki verileri görmek için yeniden giriş yapın.',
};

const BY_CODE: Record<string, Problem> = {
  UNAUTHORIZED: SIGNED_OUT,
  INVALID_CREDENTIALS: { title: 'Giriş yapılamadı', message: 'E-posta veya şifre hatalı.' },
  EMAIL_TAKEN: {
    title: 'Bu e-posta kayıtlı',
    message: 'Bu adresle bir hesap var. Giriş Yap sekmesinden devam edin.',
  },
  SYMBOL_NOT_FOUND: {
    title: 'Veri bulunamadı',
    message: 'Bu sembol için fiyat verisi bulunamadı.',
  },
  MARKET_NOT_SUPPORTED: {
    title: 'Desteklenmiyor',
    message: 'Bu piyasa için istenen veri henüz sunulmuyor.',
  },
  INVALID_SYMBOL: { title: 'Geçersiz sembol', message: 'Sembolü kontrol edip tekrar deneyin.' },
  VALIDATION_ERROR: { title: 'İstek kabul edilmedi', message: 'Bu işlem şu an yapılamıyor.' },
  RATE_LIMITED: {
    title: 'Veri kaynağı yoğun',
    message: 'Piyasa verisi sağlayıcısı şu an çok meşgul. Biraz sonra tekrar deneyin.',
  },
  TOO_MANY_REQUESTS: {
    title: 'Çok fazla istek',
    message: 'Kısa sürede çok fazla istek gönderildi. Bir dakika sonra tekrar deneyin.',
  },
  PROVIDER_UNAVAILABLE: {
    title: 'Veri kaynağı yanıt vermiyor',
    message: 'Piyasa verisi şu an alınamıyor. Biraz sonra tekrar deneyin.',
  },
};

const BY_REASON: Record<string, Problem> = {
  weak_password: { title: 'Şifre yeterince güçlü değil', message: 'Şifre, aşağıdaki kuralların hepsini sağlamalıdır.' },
  no_position: { title: 'Pozisyon yok', message: 'Temettü eklemek için önce bu varlıkta bir alış kaydedin.' },
  future_date: { title: 'Tarih gelecekte', message: 'Bugün veya daha eski bir tarih girin.' },
  not_latest: { title: 'Geri alınamadı', message: 'Yalnızca son alış veya satış geri alınabilir.' },
  position_changed: { title: 'Geri alınamadı', message: 'Pozisyon bu işlemden sonra elle düzenlenmiş.' },
  log_full: { title: 'İşlem günlüğü dolu', message: 'Yeni işlem eklenemiyor.' },
  invalid_transaction: { title: 'Yedek geçersiz', message: 'İşlem kayıtlarından biri tutarsız. Hiçbir kayıt değiştirilmedi.' },
  quantity_limit: { title: 'Adet çok büyük', message: 'Toplam adet izin verilen sınırı aşıyor.' },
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
      if (details?.list === 'price_alerts') return { title: 'Alarm sınırı', message: `En fazla ${max} alarm bekleyebilir. Birini silip tekrar deneyin.` };
      if (details?.list === 'transactions') return { title: 'İşlem günlüğü sınırı', message: `Günlükte en fazla ${max} işlem olabilir. Hiçbir kayıt değiştirilmedi.` };
      return details?.list === 'portfolio'
        ? { title: 'Portföy dolu', message: `Portföye en fazla ${max} varlık eklenebilir.` }
        : { title: 'Liste dolu', message: `Takip listesine en fazla ${max} varlık eklenebilir.` };
    }
    if (typeof details?.retry_after_seconds === 'number' && details.retry_after_seconds > 90) {
      const minutes = Math.ceil(details.retry_after_seconds / 60);
      return { title: 'Çok fazla deneme', message: `Güvenlik için kısa bir ara verildi. Yaklaşık ${minutes} dakika sonra tekrar deneyin.` };
    }
    if (details?.reason === 'already_met') {
      const now = typeof details.current_value === 'number' ? ` Şu anki değer ${quantity(details.current_value)}.` : '';
      return { title: 'Koşul şu an zaten sağlanıyor', message: `Başka bir eşik girin.${now}` };
    }
    if (details?.reason === 'no_data') {
      return { title: 'Yeterli veri yok', message: 'Bu varlık için bu alarm şu an kurulamıyor.' };
    }
    if (details?.reason === 'insufficient_quantity') {
      const held = typeof details.available === 'number' && details.available > 0 ? ` Elinizde ${quantity(details.available)} adet var.` : '';
      return { title: 'Bu kadar adet yok', message: `Satış adedi elinizdekinden fazla olamaz.${held}` };
    }
    if (details?.reason === 'out_of_order') {
      const last = typeof details.last_date === 'string' ? ` Son işlem tarihi ${calendarDay(details.last_date)}.` : '';
      return { title: 'Tarih sırası', message: `Alış ve satışlar tarih sırasıyla girilir.${last}` };
    }
    if (typeof details?.reason === 'string' && BY_REASON[details.reason]) return BY_REASON[details.reason] ?? UNKNOWN;
    if (Array.isArray(details?.symbols)) {
      return { title: 'Yedekte geçersiz sembol var', message: `${details.symbols.slice(0, 5).join(', ')}. Hiçbir kayıt değiştirilmedi.` };
    }
    if (details?.reason === 'duplicate_position') {
      return { title: 'Yedek geçersiz', message: 'Aynı varlık portföyde iki kez geçiyor. Hiçbir kayıt değiştirilmedi.' };
    }
    return (typeof body?.code === 'string' && BY_CODE[body.code]) || UNKNOWN;
  }
  if (error instanceof SessionEndedError) return SIGNED_OUT;
  if (error instanceof TimeoutError) return SLOW;
  if (error instanceof NetworkError) return OFFLINE;
  return UNKNOWN;
}
