import { StyleSheet, View } from 'react-native';

import type { PriceSeries } from '@/api/client';
import { tx } from '@/i18n';
import { calendarDay, pct } from '@/lib/format';
import { directionColors, MOMENTUM_WORD, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { AppText } from './ui';

const MOMENTUM_DIRECTION = { positive: 'bullish', negative: 'bearish', neutral: 'neutral' } as const;

function Cell({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <View style={styles.cell}>
      <AppText variant="caption" tone="muted" numberOfLines={1}>
        {label}
      </AppText>
      <AppText variant="footnote" numeric color={color} numberOfLines={1} style={{ fontWeight: '600' }}>
        {value}
      </AppText>
    </View>
  );
}

/** The last session in one line: where the price is, not where it will go. */
export function NearTermRow({ series }: { series: PriceSeries | undefined }) {
  const t = useTheme();
  const now = series?.intraday;
  if (!now) return null;
  const { change, support, resistance } = now;
  const [, momentumColor] = directionColors(t, MOMENTUM_DIRECTION[now.momentum]);
  const [, changeColor] = directionColors(t, signDirection(change));
  const near = [support, resistance].map((l) => (l ? pct(l.distance, 1) : '—')).join(' · ');
  const when = now.session_open ? tx('Bugünkü seans', "Today's session") : tx(`Son seans, ${calendarDay(now.session_date)}`, `Last session, ${calendarDay(now.session_date)}`);
  const label = [
    when,
    tx(`gün içi momentum ${MOMENTUM_WORD[now.momentum].toLowerCase()}`, `intraday momentum ${MOMENTUM_WORD[now.momentum].toLowerCase()}`),
    change === null ? '' : tx(`önceki kapanışa göre ${pct(change)}`, `${pct(change)} from the previous close`),
    support ? tx(`en yakın destek ${pct(support.distance, 1)} uzakta`, `nearest support ${pct(support.distance, 1)} away`) : '',
    resistance ? tx(`en yakın direnç ${pct(resistance.distance, 1)} uzakta`, `nearest resistance ${pct(resistance.distance, 1)} away`) : '',
  ];
  return (
    <View style={[styles.box, { backgroundColor: t.surfaceAlt }]} accessible accessibilityLabel={label.filter(Boolean).join(', ')}>
      <AppText variant="caption" tone="secondary" numberOfLines={1}>
        {when}
      </AppText>
      <View style={styles.row}>
        <Cell label={tx('Gün içi', 'Intraday')} value={MOMENTUM_WORD[now.momentum]} color={momentumColor} />
        <Cell label={tx('Ö. kapanış', 'Prev. close')} value={pct(change)} color={changeColor} />
        <Cell label={tx('Destek · Direnç', 'Support · Resistance')} value={near} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderRadius: radius.md, paddingHorizontal: space.md, paddingVertical: space.sm, gap: space.xs },
  row: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: space.sm, rowGap: space.xs },
  cell: { gap: 1 },
});
