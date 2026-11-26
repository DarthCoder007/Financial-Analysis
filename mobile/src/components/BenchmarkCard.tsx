import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { BenchmarkPeriod } from '@/api/client';
import { errorCode } from '@/api/errors';
import { useFundBenchmark } from '@/api/hooks';
import { tx } from '@/i18n';
import { calendarDay, pct } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { Bone, SkeletonGroup } from './Skeleton';
import { AppText, Card, QueryNotice, Segmented } from './ui';

type PeriodRange = BenchmarkPeriod['range'];

const PERIODS = (): { value: PeriodRange; label: string; spoken: string }[] => [
  { value: '1mo', label: tx('1A', '1M'), spoken: tx('1 ay', '1 month') },
  { value: '3mo', label: tx('3A', '3M'), spoken: tx('3 ay', '3 months') },
  { value: '6mo', label: tx('6A', '6M'), spoken: tx('6 ay', '6 months') },
  { value: '1y', label: '1Y', spoken: tx('1 yıl', '1 year') },
];

type Line = { label: string; value: number | null; main?: boolean };

/** Bars share one scale and grow from a common zero line; the signed number carries the value. */
function Bars({ lines, period }: { lines: Line[]; period: string }) {
  const t = useTheme();
  const values = lines.map((l) => l.value ?? 0);
  const low = Math.min(0, ...values);
  const span = Math.max(0, ...values) - low || 1;
  const zero = (-low / span) * 100;
  return (
    <View style={{ gap: space.md }}>
      {lines.map((l) => {
        const width = (Math.abs(l.value ?? 0) / span) * 100;
        return (
          <View
            key={l.label}
            accessible
            accessibilityLabel={`${l.label}, ${period}: ${l.value === null ? tx('veri yok', 'no data') : pct(l.value)}`}
            style={styles.line}>
            <AppText variant="footnote" tone={l.main ? 'primary' : 'secondary'} style={[styles.label, l.main && styles.strong]}>
              {l.label}
            </AppText>
            <View style={styles.track}>
              {l.value ? (
                <View
                  style={[
                    styles.bar,
                    {
                      backgroundColor: l.main ? t.text : t.neutral,
                      left: `${l.value < 0 ? zero - width : zero}%`,
                      width: `${width}%`,
                    },
                  ]}
                />
              ) : null}
              <View style={[styles.zero, { left: `${zero}%`, backgroundColor: t.textMuted }]} />
            </View>
            <AppText
              variant="footnote"
              numeric
              tone={l.value === null ? 'muted' : 'primary'}
              style={[styles.number, l.main && styles.strong]}>
              {l.value === null ? tx('Veri yok', 'No data') : pct(l.value)}
            </AppText>
          </View>
        );
      })}
    </View>
  );
}

/** Returns of a fund next to the dollar and BIST 100; all figures come from the server. */
export function BenchmarkCard({ symbol }: { symbol: string }) {
  const query = useFundBenchmark(symbol);
  const [wanted, setWanted] = useState<PeriodRange>('3mo');
  if (errorCode(query.error) === 'SYMBOL_NOT_FOUND') return null;

  const periods = query.data?.periods ?? [];
  const shown = periods.find((p) => p.range === wanted) ?? periods[0];
  const spoken = PERIODS().find((p) => p.value === shown?.range)?.spoken ?? '';

  return (
    <Card style={{ gap: space.lg }}>
      <View style={{ gap: 2 }}>
        <AppText variant="headline">{tx('Dönemsel kıyaslama', 'Period comparison')}</AppText>
        <AppText variant="footnote" tone="muted">
          {tx('Fon · Dolar · BIST 100', 'Fund · US dollar · BIST 100')}
        </AppText>
      </View>
      {shown ? (
        <>
          <Segmented
            fill
            label={tx('Kıyaslama dönemi', 'Comparison period')}
            options={PERIODS().map((p) => ({ ...p, disabled: !periods.some((d) => d.range === p.value) }))}
            value={shown.range}
            onChange={setWanted}
          />
          <Bars
            period={spoken}
            lines={[
              { label: tx('Fon', 'Fund'), value: shown.fund, main: true },
              { label: tx('Dolar', 'US dollar'), value: shown.usd_try },
              { label: 'BIST 100', value: shown.bist100 },
            ]}
          />
          <AppText variant="caption" tone="muted">
            {`${calendarDay(shown.valued_from)} – ${calendarDay(shown.valued_to)}: `}
            {tx(
              'fon fiyatlarının ait olduğu değerleme günleri. BIST 100 temettüsüz fiyat endeksidir. Geçmiş getiriler gelecek için gösterge değildir.',
              'the valuation days of the fund prices. BIST 100 is a price index without dividends. Past returns are no guide to the future.',
            )}
          </AppText>
          <AppText variant="caption" tone="muted">
            {query.data?.sources.join(' · ')}
          </AppText>
        </>
      ) : query.data ? (
        <AppText variant="footnote" tone="secondary">
          {tx('Karşılaştırma için yeterli güncel fon fiyatı yok.', 'Not enough recent fund prices for a comparison.')}
        </AppText>
      ) : query.error ? (
        <QueryNotice query={query} />
      ) : (
        <SkeletonGroup label={tx('Dönemsel kıyaslama yükleniyor', 'Loading period comparison')}>
          <View style={{ gap: space.lg }}>
            <Bone width="100%" height={34} />
            {[0, 1, 2].map((i) => (
              <Bone key={i} width="100%" height={14} />
            ))}
          </View>
        </SkeletonGroup>
      )}
    </Card>
  );
}

const styles = StyleSheet.create({
  line: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  label: { width: 60 },
  strong: { fontWeight: '700' },
  track: { flex: 1, height: 16, justifyContent: 'center' },
  bar: { position: 'absolute', height: 8, borderRadius: 2 },
  zero: { position: 'absolute', width: 1, height: 16 },
  number: { width: 72, textAlign: 'right' },
});
