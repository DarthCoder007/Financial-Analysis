import { StyleSheet, View } from 'react-native';

import type { Fundamentals } from '@/api/client';
import { errorCode } from '@/api/errors';
import { useFundamentals } from '@/api/hooks';
import { tx } from '@/i18n';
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
    return data.not_meaningful.includes(key) ? { value: tx('A/D', 'N/M'), spoken: tx('anlamlı değil', 'not meaningful') } : { value: tx('Veri yok', 'No data') };
  };
  const basis = [
    data.source,
    data.price === null ? null : tx(`${money(data.price, data.currency, 'BIST')} kapanışına göre`, `at the ${money(data.price, data.currency, 'BIST')} close`),
    data.period ? `${tx('son bilanço', 'latest balance sheet')} ${period(data.period)}` : null,
  ];
  return (
    <>
      <View>
        <Row label={tx('F/K', 'P/E')} hint={tx('Fiyat / hisse başına yıllık kâr', 'Price / annual earnings per share')} {...ratio('pe')} />
        <Row label={tx('PD/DD', 'P/B')} hint={tx('Piyasa değeri / özkaynak', 'Market cap / equity')} {...ratio('pb')} />
        <Row
          label={tx('Piyasa değeri', 'Market cap')}
          hint={tx('Tüm hisselerin toplamı', 'All shares together')}
          value={data.market_cap === null ? tx('Veri yok', 'No data') : compactAmount(data.market_cap, data.currency)}
        />
      </View>
      <AppText variant="caption" tone="muted">
        {basis.filter(Boolean).join(' · ')}
      </AppText>
      {data.not_meaningful.length ? (
        <AppText variant="caption" tone="muted">
          {tx(
            'A/D: Kaynak, sıfırın altındaki (zarar) ve 40’ın üstündeki oranları anlamlı saymaz.',
            'N/M: the source does not count ratios below zero (loss) or above 40 as meaningful.',
          )}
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
        {tx('Bu hisse için temel gösterge yayımlanmıyor.', 'No key figures are published for this stock.')}
      </AppText>
    );
  }
  if (query.error) return <QueryNotice query={query} />;
  return (
    <SkeletonGroup label={tx('Temel göstergeler yükleniyor', 'Loading key figures')}>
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
