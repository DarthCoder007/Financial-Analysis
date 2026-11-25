import type { AuditRegime, ChartStructure, MacroInfo, MarketRegime, NewsFlowInfo, RadarDirection, RadarSetup, RadarTrigger, ReportCatalyst, TechnicalStatus, TimeframeAlignment, Trend } from '@/api/client';
import type { Theme } from '@/theme/tokens';

export type Direction = 'bullish' | 'base' | 'bearish' | 'neutral';

/** Describes the current chart (not a forecast), used on watchlist rows. */
export const STATUS_WORD: Record<TechnicalStatus, string> = {
  uptrend: 'Yükselen trend',
  downtrend: 'Düşen trend',
  sideways: 'Yatay',
  overbought: 'Aşırı alım',
  oversold: 'Aşırı satım',
};

/** Direction of past prices in the market directory, not a forecast. */
export const DIRECTORY_TREND_WORD: Record<Trend, string> = {
  bullish: 'Artışa Meyilli',
  sideways: 'Yatay',
  bearish: 'Azalışa Meyilli',
};

export const TREND_NOTE = 'Eğilim etiketi geçmiş fiyatları özetler; fiyatın bundan sonra ne yapacağını söylemez.';

export function trendStyle(t: Theme, trend: Trend): { icon: 'trendUp' | 'trendDown' | 'flat'; text: string; background: string } {
  const [, text, background] = directionColors(t, trend === 'sideways' ? 'neutral' : trend);
  return { icon: trend === 'bullish' ? 'trendUp' : trend === 'bearish' ? 'trendDown' : 'flat', text, background };
}

/** One-word scenario, used on the analysis card. */
export const SCENARIO_WORD: Record<'bullish' | 'base' | 'bearish', string> = {
  bullish: 'Yükseliş',
  base: 'Dengeli',
  bearish: 'Düşüş',
};

export const SENTIMENT_WORD: Record<'bullish' | 'neutral' | 'bearish', string> = {
  bullish: 'Yükseliş',
  neutral: 'Nötr',
  bearish: 'Düşüş',
};

export const CONFIDENCE_WORD: Record<'low' | 'medium' | 'high', string> = {
  low: 'Düşük güven',
  medium: 'Orta güven',
  high: 'Yüksek güven',
};

export const TREND_WORD = { up: 'Yukarı', down: 'Aşağı', sideways: 'Yatay' } as const;
export const MOMENTUM_WORD = { positive: 'Pozitif', negative: 'Negatif', neutral: 'Nötr' } as const;
export const VOLATILITY_WORD = { low: 'Düşük', normal: 'Normal', high: 'Yüksek' } as const;

/** State of the benchmark index, not a forecast: neutral or warning colours, never green/red. */
export const REGIME_WORD: Record<MarketRegime['kind'], string> = {
  bull: 'Boğa',
  sideways: 'Yatay',
  bear_volatile: 'Yüksek Volatilite',
};

export const ALIGNMENT_WORD: Record<TimeframeAlignment['kind'], string> = {
  aligned_bullish: 'Haftalık + Günlük Yukarı',
  aligned_bearish: 'Haftalık + Günlük Aşağı',
  counter_trend_bounce: 'Tepki Yükselişi',
  pullback_in_uptrend: 'Trend İçi Düzeltme',
  mixed: 'Yön uyumu yok',
};

export const STRUCTURE_WORD: Record<ChartStructure['kind'], string> = {
  bullish_divergence: 'Pozitif Uyumsuzluk',
  bearish_divergence: 'Negatif Uyumsuzluk',
  bollinger_squeeze: 'Bollinger Sıkışması',
  squeeze_breakout_up: 'Sıkışma Kırılımı ↑',
  squeeze_breakout_down: 'Sıkışma Kırılımı ↓',
  support_retest: 'Destek Testi',
  support_breakdown: 'Destek Kırılımı',
  resistance_breakout: 'Direnç Kırılımı',
  resistance_rejection: 'Dirençten Dönüş',
};

export const AUDIT_REGIME_WORD: Record<AuditRegime, string> = { ...REGIME_WORD, unknown: 'Rejim bilgisi yok' };

export const SETUP_WORD: Record<RadarSetup, string> = {
  technical_news: 'Teknik + Haber',
  technical: 'Teknik Kırılım',
  catalyst: 'KAP/Haber',
};

export const CATALYST_WORD: Record<ReportCatalyst['catalyst_type'], string> = {
  yeni_is_iliskisi: 'Yeni iş ilişkisi',
  temettu: 'Temettü',
  bedelsiz_sermaye: 'Sermaye artırımı',
  bilanco: 'Bilanço',
  geri_alim: 'Geri alım',
  ortaklik_pay: 'Ortaklık / pay',
  dava_ceza: 'Dava / ceza',
  diger: 'Diğer',
};

/** State of the news of the last days, not a forecast. */
export const FLOW_WORD: Record<NewsFlowInfo['direction'], string> = {
  bullish: 'ağırlıklı olumlu',
  bearish: 'ağırlıklı olumsuz',
  neutral: 'yönsüz',
};

/** "Son 72s: 3 ilgili haber"; null when there is nothing to group. */
export function flowLabel(flow: NewsFlowInfo | null | undefined): string | null {
  return flow && flow.item_count > 1 ? `Son ${flow.window_hours}s: ${flow.item_count} ilgili haber` : null;
}

export const MACRO_SECTION: Record<MacroInfo['bullets'][number]['section'], string> = { tr: 'Türkiye', us: 'ABD' };

export const VOLUME_WORD = {
  confirmed: 'Hacim onaylı',
  neutral: 'Hacim onayı yok',
  weak: 'Zayıf teyit',
} as const;

export const FALLBACK_REASON: Record<string, string> = {
  no_api_key: 'API anahtarı yok',
  llm_disabled: 'LLM kapalı',
  llm_error: 'LLM geçici hatası',
  budget_exhausted: 'günlük yapay zekâ bütçesi doldu',
  refusal: 'model yanıtı reddetti',
  guard_rejected: 'metin denetimden geçmedi',
};

/** [mark colour, text colour, soft background] for a direction. */
export function directionColors(t: Theme, d: Direction): [string, string, string] {
  if (d === 'bullish') return [t.up, t.upText, t.upSoft];
  if (d === 'bearish') return [t.down, t.downText, t.downSoft];
  return [t.neutral, t.textSecondary, t.neutralSoft];
}

export type StatusStyle = { icon: 'trendUp' | 'trendDown' | 'flat' | 'alert'; mark: string; text: string; background?: string };

/**
 * Trends use the palette's direction colours. RSI extremes are outlined with neutral text instead:
 * no third hue stays distinguishable from both palettes (checked for colour vision deficiency).
 */
export function statusStyle(t: Theme, status: TechnicalStatus): StatusStyle {
  if (status === 'overbought' || status === 'oversold') return { icon: 'alert', mark: t.warn, text: t.text };
  const direction = status === 'uptrend' ? 'bullish' : status === 'downtrend' ? 'bearish' : 'neutral';
  const [, text, background] = directionColors(t, direction);
  return { icon: status === 'uptrend' ? 'trendUp' : status === 'downtrend' ? 'trendDown' : 'flat', mark: text, text, background };
}

/** Radar wording describes what matched now; it never says where the price will go. */
export const RADAR_WORD: Record<RadarDirection, string> = {
  bullish: 'Yükseliş Kurulumu',
  bearish: 'Düşüş Riski',
  neutral: 'Önemli Gelişme',
};

export const RADAR_ICON = { bullish: 'trendUp', bearish: 'trendDown', neutral: 'info' } as const;

const TRIGGER_WORD: Record<Exclude<RadarTrigger, 'technical_strength'>, string> = {
  rsi_reversal: 'RSI Dönüşü',
  macd_cross: 'MACD Kesişimi',
  bollinger_break: 'Bollinger Kırılımı',
  sma_cross: 'SMA Kesişimi',
  kap: 'KAP',
  news: 'Haber',
};

/** "RSI Dönüşü + KAP" */
export function triggerText(triggers: readonly RadarTrigger[], direction: RadarDirection): string {
  return triggers
    .map((x) => (x === 'technical_strength' ? (direction === 'bearish' ? 'Zayıf Teknik' : 'Güçlü Teknik') : TRIGGER_WORD[x]))
    .join(' + ');
}

export function signDirection(v: number | null | undefined): Direction {
  if (v === null || v === undefined || v === 0) return 'neutral';
  return v > 0 ? 'bullish' : 'bearish';
}

export function marketLabel(market: string): string {
  return market === 'NASDAQ' || market === 'NYSE' ? market : market;
}
