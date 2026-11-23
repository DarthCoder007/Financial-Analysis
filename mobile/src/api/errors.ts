import { quantity } from '@/lib/format';

/** Turns any API or network error into plain Turkish (no status codes, URLs or server text). */

export type Problem = {
  title: string;
  message: string;
};

export class TimeoutError extends Error {
  override name = 'TimeoutError';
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

const BY_CODE: Record<string, Problem> = {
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

/** Code of the API's error envelope; null for network problems. */
export function errorCode(error: unknown): string | null {
  const code = (error as { error?: { code?: unknown } } | null | undefined)?.error?.code;
  return typeof code === 'string' ? code : null;
}

export function describeError(error: unknown): Problem {
  if (error && typeof error === 'object' && 'error' in error) {
    const body = (error as { error?: { code?: unknown; details?: unknown } }).error;
    const details = body?.details as
      | { max_items?: unknown; list?: unknown; reason?: unknown; current_value?: unknown; symbols?: unknown }
      | null
      | undefined;
    const max = details?.max_items;
    if (typeof max === 'number') {
      if (details?.list === 'price_alerts') return { title: 'Alarm sınırı', message: `En fazla ${max} alarm bekleyebilir. Birini silip tekrar deneyin.` };
      return details?.list === 'portfolio'
        ? { title: 'Portföy dolu', message: `Portföye en fazla ${max} varlık eklenebilir.` }
        : { title: 'Liste dolu', message: `Takip listesine en fazla ${max} varlık eklenebilir.` };
    }
    if (details?.reason === 'already_met') {
      const now = typeof details.current_value === 'number' ? ` Şu anki değer ${quantity(details.current_value)}.` : '';
      return { title: 'Koşul şu an zaten sağlanıyor', message: `Başka bir eşik girin.${now}` };
    }
    if (details?.reason === 'no_data') {
      return { title: 'Yeterli veri yok', message: 'Bu varlık için bu alarm şu an kurulamıyor.' };
    }
    if (Array.isArray(details?.symbols)) {
      return { title: 'Yedekte geçersiz sembol var', message: `${details.symbols.slice(0, 5).join(', ')}. Hiçbir kayıt değiştirilmedi.` };
    }
    if (details?.reason === 'duplicate_position') {
      return { title: 'Yedek geçersiz', message: 'Aynı varlık portföyde iki kez geçiyor. Hiçbir kayıt değiştirilmedi.' };
    }
    return (typeof body?.code === 'string' && BY_CODE[body.code]) || UNKNOWN;
  }
  if (error instanceof TimeoutError) return SLOW;
  if (error instanceof NetworkError) return OFFLINE;
  return UNKNOWN;
}
