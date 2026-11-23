import * as WebBrowser from 'expo-web-browser';
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';

import type { AnalysisReport, MarketRegime, ReportCatalyst } from '@/api/client';
import { money, nf, period, shortDate, signed } from '@/lib/format';
import { CATALYST_WORD, REGIME_WORD, SCENARIO_WORD, VOLUME_WORD } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, Pill } from './ui';

/** "Piyasa: Boğa" — the benchmark index, not the asset. */
export function RegimeBadge({ regime }: { regime: MarketRegime }) {
  const t = useTheme();
  const bear = regime.kind === 'bear_volatile';
  return (
    <Pill
      label={`Piyasa: ${REGIME_WORD[regime.kind]}`}
      color={bear ? t.warnText : t.textSecondary}
      background={bear ? t.warnSoft : t.surfaceAlt}
      accessibilityLabel={`Piyasa rejimi: ${REGIME_WORD[regime.kind]}, ${regime.benchmark_name}, ${shortDate(regime.as_of)} kapanışı`}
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
      accessibilityLabel={`Geçersiz kılma eşiği: ${condition}`}>
      <AppText variant="footnote" tone="secondary">
        {narrow ? 'Geçersiz' : 'Geçersiz kılma'} · {above ? SCENARIO_WORD.bearish : SCENARIO_WORD.bullish}
      </AppText>
      <AppText variant="footnote" numeric style={{ fontWeight: '600' }}>
        {money(level, report.currency, report.market)} {above ? 'üstü' : 'altı'}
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
  const { relative_strength: rs, volume, valuation, regime_effect: regimeEffect } = report.factors;
  const figure = (key: 'pe' | 'pb') => (valuation?.not_meaningful.includes(key) ? 'anlamsız' : nf(valuation?.[key], 2));
  return (
    <>
      {rs ? (
        <FactorRow
          label="Göreceli güç (5 / 20 gün)"
          value={`${points(rs.alpha_5d)} / ${points(rs.alpha_20d)} puan`}
          note={`${rs.benchmark_name} karşısında · teknik skora etkisi ${signed(rs.effect, 2)}`}
        />
      ) : null}
      {volume ? (
        <FactorRow
          label="Hacim / 20 günlük ortalama"
          value={`${nf(volume.ratio, 2)} kat`}
          note={`${VOLUME_WORD[volume.confirmation]} · teknik skora etkisi ${signed(volume.effect, 2)}`}
        />
      ) : null}
      {valuation ? (
        <FactorRow
          label="F/K · PD/DD"
          value={`${figure('pe')} · ${figure('pb')}`}
          note={[valuation.source, valuation.period ? period(valuation.period) : null, `birleşik skora etkisi ${signed(valuation.effect, 2)}`]
            .filter(Boolean)
            .join(' · ')}
        />
      ) : null}
      {regimeEffect ? (
        <FactorRow label="Piyasa rejimi" value={signed(regimeEffect, 2)} note="Aşırı satım sinyali zayıf piyasada yarım sayılır" />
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
      accessibilityLabel={`${CATALYST_WORD[catalyst.catalyst_type]}: ${text}. Kaynağı aç`}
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

const styles = StyleSheet.create({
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
