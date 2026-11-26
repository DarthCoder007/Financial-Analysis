import { Pressable, StyleSheet, View } from 'react-native';

import type { FxRateItem, FxRates } from '@/api/client';
import { tx } from '@/i18n';
import { clockTime, nf, pct } from '@/lib/format';
import { directionColors, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { Bone, SkeletonGroup } from './Skeleton';
import { AppText, Dot } from './ui';

const SHORT_LABEL = (): Partial<Record<FxRateItem['code'], string>> => ({ GRAMTRY: tx('Gram Altın', 'Gold (gram)') });
const BAND: readonly FxRateItem['code'][] = ['USDTRY', 'EURTRY', 'GRAMTRY'];

export function rateValue(rate: FxRateItem): string {
  const s = nf(rate.value, rate.decimals);
  return rate.currency === 'USD' ? `$${s}` : tx(`${s} ₺`, `₺${s}`);
}

/** When and where the rates come from: "14:05 · Yahoo Finance". */
export function ratesOrigin(rates: FxRates): string {
  const sources = [...new Set(rates.items.map((i) => i.source))];
  return `${clockTime(Date.parse(rates.fetched_at))} · ${sources.join(', ')}`;
}

type Query = { data?: FxRates; error: unknown; isPending: boolean };

export function LiveRatesBand({ rates, onPress }: { rates: Query; onPress: () => void }) {
  const t = useTheme();
  const items = BAND.flatMap((code) => rates.data?.items.find((i) => i.code === code) ?? []);
  const spoken = items.map((i) => `${SHORT_LABEL()[i.code] ?? i.label} ${rateValue(i)}, ${tx('günlük', 'daily')} ${pct(i.change_1d)}`).join('. ');
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={tx(`Canlı Kur. ${spoken || 'Kurlar yükleniyor'}. Döviz sayfasını aç`, `Live rates. ${spoken || 'Loading rates'}. Open the FX page`)}
      style={({ pressed }) => [styles.band, { backgroundColor: t.surface, borderColor: t.border, opacity: pressed ? 0.7 : 1 }]}>
      <View style={styles.head}>
        <Dot color={rates.data && !rates.error ? t.success : t.neutral} size={7} />
        <AppText variant="callout" style={{ fontWeight: '700' }}>
          {tx('Canlı Kur', 'Live rates')}
        </AppText>
        <AppText variant="caption" tone="muted" numberOfLines={1} style={{ flex: 1, textAlign: 'right' }}>
          {rates.data ? clockTime(Date.parse(rates.data.fetched_at)) : ''}
        </AppText>
        <Icon name="chevronRight" size={16} color={t.textMuted} />
      </View>
      {items.length ? (
        items.map((i) => {
          const [, color] = directionColors(t, signDirection(i.change_1d));
          return (
            <View key={i.code} style={styles.row}>
              <AppText variant="footnote" tone="secondary" numberOfLines={1} style={{ flex: 1 }}>
                {SHORT_LABEL()[i.code] ?? i.label}
              </AppText>
              <AppText variant="callout" numeric style={{ fontWeight: '600' }}>
                {rateValue(i)}
              </AppText>
              <AppText variant="caption" numeric color={color} style={styles.change}>
                {pct(i.change_1d)}
              </AppText>
            </View>
          );
        })
      ) : rates.isPending ? (
        <SkeletonGroup label={tx('Kurlar yükleniyor', 'Loading rates')}>
          <View style={{ gap: space.md, paddingVertical: space.xs }}>
            <Bone height={14} />
            <Bone height={14} />
            <Bone height={14} />
          </View>
        </SkeletonGroup>
      ) : (
        <AppText variant="footnote" tone="muted">
          {tx('Kurlar şu anda alınamıyor.', 'Rates cannot be loaded right now.')}
        </AppText>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  band: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, padding: space.lg, gap: space.sm },
  head: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingBottom: space.xs },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 24 },
  change: { minWidth: 58, textAlign: 'right', fontWeight: '600' },
});
