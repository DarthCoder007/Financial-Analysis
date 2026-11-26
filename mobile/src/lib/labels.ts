import type { AuditRegime, ChartStructure, MacroInfo, MarketRegime, NewsFlowInfo, RadarDirection, RadarSetup, RadarTrigger, ReportCatalyst, TechnicalStatus, TimeframeAlignment, Trend } from '@/api/client';
import { localized, tx } from '@/i18n';
import type { Theme } from '@/theme/tokens';

export type Direction = 'bullish' | 'base' | 'bearish' | 'neutral';

/** Describes the current chart (not a forecast), used on watchlist rows. */
export const STATUS_WORD = localized<Record<TechnicalStatus, string>>({
  tr: { uptrend: 'Yükselen trend', downtrend: 'Düşen trend', sideways: 'Yatay', overbought: 'Aşırı alım', oversold: 'Aşırı satım' },
  en: { uptrend: 'Uptrend', downtrend: 'Downtrend', sideways: 'Sideways', overbought: 'Overbought', oversold: 'Oversold' },
});

/** Direction of past prices in the market directory, not a forecast. */
export const DIRECTORY_TREND_WORD = localized<Record<Trend, string>>({
  tr: { bullish: 'Artışa Meyilli', sideways: 'Yatay', bearish: 'Azalışa Meyilli' },
  en: { bullish: 'Leaning Up', sideways: 'Sideways', bearish: 'Leaning Down' },
});

export const TREND_NOTE = (): string =>
  tx(
    'Eğilim etiketi geçmiş fiyatları özetler; fiyatın bundan sonra ne yapacağını söylemez.',
    'The trend label sums up past prices; it does not say what the price will do next.',
  );

export function trendStyle(t: Theme, trend: Trend): { icon: 'trendUp' | 'trendDown' | 'flat'; text: string; background: string } {
  const [, text, background] = directionColors(t, trend === 'sideways' ? 'neutral' : trend);
  return { icon: trend === 'bullish' ? 'trendUp' : trend === 'bearish' ? 'trendDown' : 'flat', text, background };
}

/** One-word scenario, used on the analysis card. */
export const SCENARIO_WORD = localized<Record<'bullish' | 'base' | 'bearish', string>>({
  tr: { bullish: 'Yükseliş', base: 'Dengeli', bearish: 'Düşüş' },
  en: { bullish: 'Bullish', base: 'Balanced', bearish: 'Bearish' },
});

export const SENTIMENT_WORD = localized<Record<'bullish' | 'neutral' | 'bearish', string>>({
  tr: { bullish: 'Yükseliş', neutral: 'Nötr', bearish: 'Düşüş' },
  en: { bullish: 'Bullish', neutral: 'Neutral', bearish: 'Bearish' },
});

export const CONFIDENCE_WORD = localized<Record<'low' | 'medium' | 'high', string>>({
  tr: { low: 'Düşük güven', medium: 'Orta güven', high: 'Yüksek güven' },
  en: { low: 'Low confidence', medium: 'Medium confidence', high: 'High confidence' },
});

export const TREND_WORD = localized<Record<'up' | 'down' | 'sideways', string>>({
  tr: { up: 'Yukarı', down: 'Aşağı', sideways: 'Yatay' },
  en: { up: 'Up', down: 'Down', sideways: 'Sideways' },
});
export const MOMENTUM_WORD = localized<Record<'positive' | 'negative' | 'neutral', string>>({
  tr: { positive: 'Pozitif', negative: 'Negatif', neutral: 'Nötr' },
  en: { positive: 'Positive', negative: 'Negative', neutral: 'Neutral' },
});
export const VOLATILITY_WORD = localized<Record<'low' | 'normal' | 'high', string>>({
  tr: { low: 'Düşük', normal: 'Normal', high: 'Yüksek' },
  en: { low: 'Low', normal: 'Normal', high: 'High' },
});

/** State of the benchmark index, not a forecast: neutral or warning colours, never green/red. */
export const REGIME_WORD = localized<Record<MarketRegime['kind'], string>>({
  tr: { bull: 'Boğa', sideways: 'Yatay', bear_volatile: 'Yüksek Volatilite' },
  en: { bull: 'Bull', sideways: 'Sideways', bear_volatile: 'High Volatility' },
});

export const ALIGNMENT_WORD = localized<Record<TimeframeAlignment['kind'], string>>({
  tr: {
    aligned_bullish: 'Haftalık + Günlük Yukarı',
    aligned_bearish: 'Haftalık + Günlük Aşağı',
    counter_trend_bounce: 'Tepki Yükselişi',
    pullback_in_uptrend: 'Trend İçi Düzeltme',
    mixed: 'Yön uyumu yok',
  },
  en: {
    aligned_bullish: 'Weekly + Daily Up',
    aligned_bearish: 'Weekly + Daily Down',
    counter_trend_bounce: 'Relief Rally',
    pullback_in_uptrend: 'Pullback in Uptrend',
    mixed: 'No alignment',
  },
});

export const STRUCTURE_WORD = localized<Record<ChartStructure['kind'], string>>({
  tr: {
    bullish_divergence: 'Pozitif Uyumsuzluk',
    bearish_divergence: 'Negatif Uyumsuzluk',
    bollinger_squeeze: 'Bollinger Sıkışması',
    squeeze_breakout_up: 'Sıkışma Kırılımı ↑',
    squeeze_breakout_down: 'Sıkışma Kırılımı ↓',
    support_retest: 'Destek Testi',
    support_breakdown: 'Destek Kırılımı',
    resistance_breakout: 'Direnç Kırılımı',
    resistance_rejection: 'Dirençten Dönüş',
  },
  en: {
    bullish_divergence: 'Bullish Divergence',
    bearish_divergence: 'Bearish Divergence',
    bollinger_squeeze: 'Bollinger Squeeze',
    squeeze_breakout_up: 'Squeeze Breakout ↑',
    squeeze_breakout_down: 'Squeeze Breakout ↓',
    support_retest: 'Support Retest',
    support_breakdown: 'Support Breakdown',
    resistance_breakout: 'Resistance Breakout',
    resistance_rejection: 'Resistance Rejection',
  },
});

export const AUDIT_REGIME_WORD = localized<Record<AuditRegime, string>>({
  tr: { bull: 'Boğa', sideways: 'Yatay', bear_volatile: 'Yüksek Volatilite', unknown: 'Rejim bilgisi yok' },
  en: { bull: 'Bull', sideways: 'Sideways', bear_volatile: 'High Volatility', unknown: 'No regime data' },
});

export const SETUP_WORD = localized<Record<RadarSetup, string>>({
  tr: { technical_news: 'Teknik + Haber', technical: 'Teknik Kırılım', catalyst: 'KAP/Haber' },
  en: { technical_news: 'Technical + News', technical: 'Technical Break', catalyst: 'KAP/News' },
});

export const CATALYST_WORD = localized<Record<ReportCatalyst['catalyst_type'], string>>({
  tr: {
    yeni_is_iliskisi: 'Yeni iş ilişkisi',
    temettu: 'Temettü',
    bedelsiz_sermaye: 'Sermaye artırımı',
    bilanco: 'Bilanço',
    geri_alim: 'Geri alım',
    ortaklik_pay: 'Ortaklık / pay',
    dava_ceza: 'Dava / ceza',
    diger: 'Diğer',
  },
  en: {
    yeni_is_iliskisi: 'New business',
    temettu: 'Dividend',
    bedelsiz_sermaye: 'Capital increase',
    bilanco: 'Financial report',
    geri_alim: 'Buyback',
    ortaklik_pay: 'Stake / shares',
    dava_ceza: 'Lawsuit / penalty',
    diger: 'Other',
  },
});

/** State of the news of the last days, not a forecast. */
export const FLOW_WORD = localized<Record<NewsFlowInfo['direction'], string>>({
  tr: { bullish: 'ağırlıklı olumlu', bearish: 'ağırlıklı olumsuz', neutral: 'yönsüz' },
  en: { bullish: 'mostly positive', bearish: 'mostly negative', neutral: 'no clear direction' },
});

/** "Son 72s: 3 ilgili haber"; null when there is nothing to group. */
export function flowLabel(flow: NewsFlowInfo | null | undefined): string | null {
  if (!flow || flow.item_count <= 1) return null;
  return tx(`Son ${flow.window_hours}s: ${flow.item_count} ilgili haber`, `Last ${flow.window_hours}h: ${flow.item_count} related stories`);
}

export const MACRO_SECTION = localized<Record<MacroInfo['bullets'][number]['section'], string>>({
  tr: { tr: 'Türkiye', us: 'ABD' },
  en: { tr: 'Türkiye', us: 'US' },
});

export const VOLUME_WORD = localized<Record<'confirmed' | 'neutral' | 'weak', string>>({
  tr: { confirmed: 'Hacim onaylı', neutral: 'Hacim onayı yok', weak: 'Zayıf teyit' },
  en: { confirmed: 'Volume confirmed', neutral: 'No volume confirmation', weak: 'Weak confirmation' },
});

export const FALLBACK_REASON = localized<Record<string, string>>({
  tr: {
    no_api_key: 'API anahtarı yok',
    llm_disabled: 'LLM kapalı',
    llm_error: 'LLM geçici hatası',
    budget_exhausted: 'günlük yapay zekâ bütçesi doldu',
    refusal: 'model yanıtı reddetti',
    guard_rejected: 'metin denetimden geçmedi',
    user_quota: 'günlük kişisel yapay zekâ limiti doldu',
  },
  en: {
    no_api_key: 'no API key',
    llm_disabled: 'LLM switched off',
    llm_error: 'temporary LLM error',
    budget_exhausted: 'daily AI budget used up',
    refusal: 'the model declined',
    guard_rejected: 'text failed the checks',
    user_quota: 'daily personal AI limit reached',
  },
});

/** Shown instead of the template note when the device used up its own daily AI limit. */
export function quotaNote(): string {
  return tx(
    'Günlük kişisel AI analiz limitinize ulaştınız; deterministik teknik özet gösteriliyor',
    'You have reached your daily personal AI analysis limit; showing the deterministic technical summary',
  );
}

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
export const RADAR_WORD = localized<Record<RadarDirection, string>>({
  tr: { bullish: 'Yükseliş Kurulumu', bearish: 'Düşüş Riski', neutral: 'Önemli Gelişme' },
  en: { bullish: 'Bullish Setup', bearish: 'Downside Risk', neutral: 'Key Development' },
});

export const RADAR_ICON = { bullish: 'trendUp', bearish: 'trendDown', neutral: 'info' } as const;

const TRIGGER_WORD = localized<Record<Exclude<RadarTrigger, 'technical_strength'>, string>>({
  tr: { rsi_reversal: 'RSI Dönüşü', macd_cross: 'MACD Kesişimi', bollinger_break: 'Bollinger Kırılımı', sma_cross: 'SMA Kesişimi', kap: 'KAP', news: 'Haber' },
  en: { rsi_reversal: 'RSI Reversal', macd_cross: 'MACD Cross', bollinger_break: 'Bollinger Break', sma_cross: 'SMA Cross', kap: 'KAP', news: 'News' },
});

/** "RSI Dönüşü + KAP" */
export function triggerText(triggers: readonly RadarTrigger[], direction: RadarDirection): string {
  return triggers
    .map((x) =>
      x === 'technical_strength'
        ? direction === 'bearish'
          ? tx('Zayıf Teknik', 'Weak Technicals')
          : tx('Güçlü Teknik', 'Strong Technicals')
        : TRIGGER_WORD[x],
    )
    .join(' + ');
}

export function signDirection(v: number | null | undefined): Direction {
  if (v === null || v === undefined || v === 0) return 'neutral';
  return v > 0 ? 'bullish' : 'bearish';
}

export function marketLabel(market: string): string {
  return market === 'NASDAQ' || market === 'NYSE' ? market : market;
}
