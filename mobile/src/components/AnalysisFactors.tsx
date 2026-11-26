import * as WebBrowser from 'expo-web-browser';
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';

import type { AnalysisReport, MacroInfo, MarketRegime, NewsFlowInfo, ReportCatalyst } from '@/api/client';
import { tx } from '@/i18n';
import { calendarDay, money, nf, percent, period, relativeTime, shortDate, signed } from '@/lib/format';
import {
  ALIGNMENT_WORD,
  CATALYST_WORD,
  directionColors,
  FLOW_WORD,
  MACRO_SECTION,
  MOMENTUM_WORD,
  REGIME_WORD,
  SCENARIO_WORD,
  STRUCTURE_WORD,
  TREND_WORD,
  VOLUME_WORD,
} from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, Dot, Pill } from './ui';

/** "Piyasa: Boğa" — the benchmark index, not the asset. */
export function RegimeBadge({ regime }: { regime: MarketRegime }) {
  const t = useTheme();
  const bear = regime.kind === 'bear_volatile';
  return (
    <Pill
      label={`${tx('Piyasa', 'Market')}: ${REGIME_WORD[regime.kind]}`}
      color={bear ? t.warnText : t.textSecondary}
      background={bear ? t.warnSoft : t.surfaceAlt}
      accessibilityLabel={tx(
        `Piyasa rejimi: ${REGIME_WORD[regime.kind]}, ${regime.benchmark_name}, ${shortDate(regime.as_of)} kapanışı`,
        `Market regime: ${REGIME_WORD[regime.kind]}, ${regime.benchmark_name}, ${shortDate(regime.as_of)} close`,
      )}
    />
  );
}

const LEVEL_EVENTS = new Set(['support_retest', 'support_breakdown', 'resistance_breakout', 'resistance_rejection']);

/** One badge for the chart: the warning first, then divergence or squeeze, the timeframes, a level. */
export function ChartBadge({ report }: { report: AnalysisReport }) {
  const t = useTheme();
  const alignment = report.timeframe_alignment ?? null;
  const structures = report.chart_structures ?? [];
  const bounce = alignment?.kind === 'counter_trend_bounce';
  const structure = structures.find((s) => !LEVEL_EVENTS.has(s.kind)) ?? (!alignment || alignment.kind === 'mixed' ? structures[0] : undefined);
  if (!bounce && !structure && (!alignment || alignment.kind === 'mixed')) return null;
  const label = !bounce && structure ? STRUCTURE_WORD[structure.kind] : alignment ? ALIGNMENT_WORD[alignment.kind] : '';
  return (
    <Pill
      label={label}
      color={bounce ? t.warnText : t.textSecondary}
      background={bounce ? t.warnSoft : t.surfaceAlt}
      accessibilityLabel={`${tx('Grafik', 'Chart')}: ${
        !bounce && structure
          ? structure.text
          : tx(
              `${label}, haftalık trend ${TREND_WORD[alignment!.weekly.direction]}, günlük görünüm ${TREND_WORD[alignment!.daily]}`,
              `${label}, weekly trend ${TREND_WORD[alignment!.weekly.direction]}, daily view ${TREND_WORD[alignment!.daily]}`,
            )
      }`}
    />
  );
}

/** Below this width the labels of the analysis card are shortened or wrap. */
export const NARROW = 360;

/** One line; the full sentence is in the "Senaryolar" panel. */
export function InvalidationBox({ report }: { report: AnalysisReport }) {
  const t = useTheme();
  const narrow = useWindowDimensions().width < NARROW;
  const { invalidation_level: level, invalidation_condition: condition, last_price: last } = report;
  if (level === null || !condition) return null;
  const above = last !== null && level > last;
  return (
    <View
      style={[styles.box, { backgroundColor: t.surfaceAlt }]}
      accessible
      accessibilityLabel={`${tx('Geçersiz kılma eşiği', 'Invalidation level')}: ${condition}`}>
      <AppText variant="footnote" tone="secondary">
        {narrow ? tx('Geçersiz', 'Invalid') : tx('Geçersiz kılma', 'Invalidation')} · {above ? SCENARIO_WORD.bearish : SCENARIO_WORD.bullish}
      </AppText>
      <AppText variant="footnote" numeric style={{ fontWeight: '600' }}>
        {money(level, report.currency, report.market)} {above ? tx('üstü', 'or above') : tx('altı', 'or below')}
      </AppText>
    </View>
  );
}

function FactorRow({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <View style={{ gap: 2 }} accessible accessibilityLabel={`${label}: ${value}. ${note}`}>
      <View style={styles.row}>
        <AppText variant="footnote" tone="secondary" style={{ flexShrink: 1 }}>
          {label}
        </AppText>
        <AppText variant="footnote" numeric style={{ fontWeight: '600' }}>
          {value}
        </AppText>
      </View>
      <AppText variant="caption" tone="muted">
        {note}
      </AppText>
    </View>
  );
}

const points = (ratio: number) => signed(ratio * 100, 1);

/** Layers of the score: relative strength, volume, key figures and market regime. */
export function FactorRows({ report }: { report: AnalysisReport }) {
  const { relative_strength: rs, sector_relative_strength: sector, volume, valuation, regime_effect: regimeEffect } = report.factors;
  const figure = (key: 'pe' | 'pb') => (valuation?.not_meaningful.includes(key) ? tx('anlamsız', 'n/m') : nf(valuation?.[key], 2));
  return (
    <>
      {rs ? (
        <FactorRow
          label={tx('Göreceli güç (5 / 20 gün)', 'Relative strength (5 / 20 days)')}
          value={`${points(rs.alpha_5d)} / ${points(rs.alpha_20d)} ${tx('puan', 'pts')}`}
          note={tx(
            `${rs.benchmark_name} karşısında · ${calendarDay(rs.as_of.slice(0, 10))} kapanışı · teknik skora etkisi ${signed(rs.effect, 2)}`,
            `against ${rs.benchmark_name} · ${calendarDay(rs.as_of.slice(0, 10))} close · effect on technical score ${signed(rs.effect, 2)}`,
          )}
        />
      ) : null}
      {sector ? (
        <FactorRow
          label={tx('Sektör kıyası (5 / 20 gün)', 'Sector comparison (5 / 20 days)')}
          value={`${points(sector.alpha_5d)} / ${points(sector.alpha_20d)} ${tx('puan', 'pts')}`}
          note={tx(
            `${sector.benchmark_name} karşısında · ${calendarDay(sector.as_of.slice(0, 10))} kapanışı · bağlam, skora girmez`,
            `against ${sector.benchmark_name} · ${calendarDay(sector.as_of.slice(0, 10))} close · context, not in the score`,
          )}
        />
      ) : null}
      {volume ? (
        <FactorRow
          label={tx('Hacim / 20 günlük ortalama', 'Volume / 20-day average')}
          value={tx(`${nf(volume.ratio, 2)} kat`, `${nf(volume.ratio, 2)}×`)}
          note={`${VOLUME_WORD[volume.confirmation]} · ${tx('teknik skora etkisi', 'effect on technical score')} ${signed(volume.effect, 2)}`}
        />
      ) : null}
      {valuation ? (
        <FactorRow
          label={tx('F/K · PD/DD', 'P/E · P/B')}
          value={`${figure('pe')} · ${figure('pb')}`}
          note={[valuation.source, valuation.period ? period(valuation.period) : null, `${tx('birleşik skora etkisi', 'effect on combined score')} ${signed(valuation.effect, 2)}`]
            .filter(Boolean)
            .join(' · ')}
        />
      ) : null}
      {regimeEffect ? (
        <FactorRow
          label={tx('Piyasa rejimi', 'Market regime')}
          value={signed(regimeEffect, 2)}
          note={tx('Aşırı satım sinyali zayıf piyasada yarım sayılır', 'An oversold signal counts half in a weak market')}
        />
      ) : null}
    </>
  );
}

const share = (ratio: number) => percent(Math.abs(ratio) * 100, 1);
const side = (ratio: number) => `${share(ratio)} ${ratio < 0 ? tx('altında', 'below') : tx('üzerinde', 'above')}`;

/** Weekly main trend, the daily view and the verified structures of the daily chart. */
export function ChartRows({ report }: { report: AnalysisReport }) {
  const alignment = report.timeframe_alignment;
  const structures = report.chart_structures ?? [];
  const session = alignment?.session;
  const weekly = alignment?.weekly;
  return (
    <>
      {alignment && weekly ? (
        <FactorRow
          label={tx('Trend (haftalık / günlük)', 'Trend (weekly / daily)')}
          value={`${TREND_WORD[weekly.direction]} / ${TREND_WORD[alignment.daily]}`}
          note={[
            ALIGNMENT_WORD[alignment.kind],
            weekly.price_vs_sma50 === null
              ? tx(`haftalık EMA20'nin ${side(weekly.price_vs_ema20)}`, `${side(weekly.price_vs_ema20)} the weekly EMA20`)
              : tx(`haftalık SMA50'nin ${side(weekly.price_vs_sma50)}`, `${side(weekly.price_vs_sma50)} the weekly SMA50`),
            weekly.ema20_slope_8w < 0
              ? tx(`EMA20 8 haftada ${share(weekly.ema20_slope_8w)} geriledi`, `EMA20 fell ${share(weekly.ema20_slope_8w)} in 8 weeks`)
              : tx(`EMA20 8 haftada ${share(weekly.ema20_slope_8w)} yükseldi`, `EMA20 rose ${share(weekly.ema20_slope_8w)} in 8 weeks`),
            alignment.effect ? `${tx('birleşik skora etkisi', 'effect on combined score')} ${signed(alignment.effect, 2)}` : null,
          ]
            .filter(Boolean)
            .join(' · ')}
        />
      ) : null}
      {structures.map((s) => (
        <AppText key={s.kind} variant="footnote" tone="secondary">
          • {s.text}
        </AppText>
      ))}
      {session ? (
        <AppText variant="caption" tone="muted">
          {tx('Devam eden seans', 'Current session')}:{' '}
          {session.vwap_distance === null
            ? ''
            : tx(`VWAP'ın ${side(session.vwap_distance)} · `, `${side(session.vwap_distance)} VWAP · `)}
          momentum {MOMENTUM_WORD[session.momentum].toLowerCase()} {tx('(skora girmez)', '(not in the score)')}
        </AppText>
      ) : null}
    </>
  );
}

export function CatalystRow({ catalyst }: { catalyst: ReportCatalyst }) {
  const t = useTheme();
  const text = catalyst.impact_summary ?? catalyst.title;
  return (
    <Pressable
      onPress={() => void WebBrowser.openBrowserAsync(catalyst.url)}
      accessibilityRole="link"
      accessibilityLabel={`${CATALYST_WORD[catalyst.catalyst_type]}: ${text}. ${tx('Kaynağı aç', 'Open source')}`}
      style={({ pressed }) => [styles.catalyst, { opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="caption" tone="muted">
          {CATALYST_WORD[catalyst.catalyst_type]} · {shortDate(catalyst.published_at)}
        </AppText>
        <AppText variant="footnote">{text}</AppText>
      </View>
      <Icon name="external" size={16} color={t.textMuted} />
    </Pressable>
  );
}

/** "Son 72 saat: 5 haber, 2 olay · ağırlıklı olumlu" */
export function flowHint(flow: NewsFlowInfo): string {
  return tx(
    `Son ${flow.window_hours} saat: ${flow.item_count} haber, ${flow.story_count} olay · ${FLOW_WORD[flow.direction]}`,
    `Last ${flow.window_hours} hours: ${flow.item_count} news, ${flow.story_count} stories · ${FLOW_WORD[flow.direction]}`,
  );
}

/** The stories behind the hint, weightiest first. */
export function StoryRows({ flow }: { flow: NewsFlowInfo }) {
  const t = useTheme();
  return flow.stories.map((s) => (
    <View key={s.id} style={styles.story} accessible accessibilityLabel={`${s.title}. ${FLOW_WORD[s.direction]}, ${s.item_count} haber`}>
      <View style={{ paddingTop: 6 }}>
        <Dot color={directionColors(t, s.direction)[0]} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="footnote">{s.title}</AppText>
        <AppText variant="caption" tone="muted">
          {relativeTime(s.updated_at)}
          {s.item_count > 1 ? ` · ${s.item_count} ${tx('haber', 'news')}` : ''}
        </AppText>
      </View>
    </View>
  ));
}

/** The markets as a whole. */
export function MacroRows({ macro }: { macro: MacroInfo }) {
  return (
    <>
      {macro.bullets.map((b) => (
        <View key={b.section} style={{ gap: 2 }} accessible>
          <AppText variant="caption" tone="muted">
            {MACRO_SECTION[b.section]}
          </AppText>
          <AppText variant="footnote" tone="secondary">
            {b.text}
          </AppText>
        </View>
      ))}
      <AppText variant="caption" tone="muted">
        {macro.mode === 'llm' ? tx('Yapay zeka özeti', 'AI summary') : tx('Kural özeti', 'Rule-based summary')} · {relativeTime(macro.as_of)}
      </AppText>
    </>
  );
}

const styles = StyleSheet.create({
  story: { flexDirection: 'row', gap: space.sm },
  box: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    columnGap: space.sm,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
  },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: space.sm },
  catalyst: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
});
