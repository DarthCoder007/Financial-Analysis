import { StyleSheet, View } from 'react-native';

import type { Fundamentals } from '@/api/client';
import { errorCode } from '@/api/errors';
import { useFundamentals } from '@/api/hooks';
import { compactAmount, money, nf, period } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { Bone, SkeletonGroup } from './Skeleton';
import { AppText, QueryNotice } from './ui';

function Row({ label, hint, value, spoken }: { label: string; hint: string; value: string; spoken?: string }) {
  const t = useTheme();
  return (
    <View
      accessible
      accessibilityLabel={`${label}, ${hint}: ${spoken ?? value}`}
      style={[styles.row, { borderBottomColor: t.border }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {label}
        </AppText>
        <AppText variant="caption" tone="muted">
          {hint}
        </AppText>
      </View>
      <AppText variant="headline" numeric>
        {value}
      </AppText>
    </View>
  );
}

function Values({ data }: { data: Fundamentals }) {
  const ratio = (key: 'pe' | 'pb') => {
    if (data[key] !== null) return { value: nf(data[key], 1) };
    return data.not_meaningful.includes(key) ? { value: 'A/D', spoken: 'anlamlı değil' } : { value: 'Veri yok' };
  };
  const basis = [
    data.source,
    data.price === null ? null : `${money(data.price, data.currency, 'BIST')} kapanışına göre`,
    data.period ? `son bilanço ${period(data.period)}` : null,
  ];
  return (
    <>
      <View>
        <Row label="F/K" hint="Fiyat / hisse başına yıllık kâr" {...ratio('pe')} />
        <Row label="PD/DD" hint="Piyasa değeri / özkaynak" {...ratio('pb')} />
        <Row
          label="Piyasa değeri"
          hint="Tüm hisselerin toplamı"
          value={data.market_cap === null ? 'Veri yok' : compactAmount(data.market_cap, data.currency)}
        />
      </View>
      <AppText variant="caption" tone="muted">
        {basis.filter(Boolean).join(' · ')}
      </AppText>
      {data.not_meaningful.length ? (
        <AppText variant="caption" tone="muted">
          A/D: Kaynak, sıfırın altındaki (zarar) ve 40’ın üstündeki oranları anlamlı saymaz.
        </AppText>
      ) : null}
    </>
  );
}

/** Key figures of a BIST company; mounted (and loaded) when its section is opened. */
export function FundamentalsPanel({ symbol }: { symbol: string }) {
  const query = useFundamentals(symbol);
  if (query.data) return <Values data={query.data} />;
  if (errorCode(query.error) === 'SYMBOL_NOT_FOUND') {
    return (
      <AppText variant="footnote" tone="secondary">
        Bu hisse için temel gösterge yayımlanmıyor.
      </AppText>
    );
  }
  if (query.error) return <QueryNotice query={query} />;
  return (
    <SkeletonGroup label="Temel göstergeler yükleniyor">
      <View style={{ gap: space.lg }}>
        {[0, 1, 2].map((i) => (
          <View key={i} style={styles.bone}>
            <Bone width={120} height={16} />
            <Bone width={64} height={16} />
          </View>
        ))}
      </View>
    </SkeletonGroup>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingVertical: space.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  bone: { flexDirection: 'row', justifyContent: 'space-between' },
});
