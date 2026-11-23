import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { BenchmarkPeriod } from '@/api/client';
import { errorCode } from '@/api/errors';
import { useFundBenchmark } from '@/api/hooks';
import { calendarDay, pct } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { Bone, SkeletonGroup } from './Skeleton';
import { AppText, Card, QueryNotice, Segmented } from './ui';

type PeriodRange = BenchmarkPeriod['range'];

const PERIODS: { value: PeriodRange; label: string; spoken: string }[] = [
  { value: '1mo', label: '1A', spoken: '1 ay' },
  { value: '3mo', label: '3A', spoken: '3 ay' },
  { value: '6mo', label: '6A', spoken: '6 ay' },
  { value: '1y', label: '1Y', spoken: '1 yıl' },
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
            accessibilityLabel={`${l.label}, ${period}: ${l.value === null ? 'veri yok' : pct(l.value)}`}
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
              {l.value === null ? 'Veri yok' : pct(l.value)}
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
  const spoken = PERIODS.find((p) => p.value === shown?.range)?.spoken ?? '';

  return (
    <Card style={{ gap: space.lg }}>
      <View style={{ gap: 2 }}>
        <AppText variant="headline">Dönemsel kıyaslama</AppText>
        <AppText variant="footnote" tone="muted">
          Fon · Dolar · BIST 100
        </AppText>
      </View>
      {shown ? (
        <>
          <Segmented
            fill
            label="Kıyaslama dönemi"
            options={PERIODS.map((p) => ({ ...p, disabled: !periods.some((d) => d.range === p.value) }))}
            value={shown.range}
            onChange={setWanted}
          />
          <Bars
            period={spoken}
            lines={[
              { label: 'Fon', value: shown.fund, main: true },
              { label: 'Dolar', value: shown.usd_try },
              { label: 'BIST 100', value: shown.bist100 },
            ]}
          />
          <AppText variant="caption" tone="muted">
            {`${calendarDay(shown.valued_from)} – ${calendarDay(shown.valued_to)}: fon fiyatlarının ait olduğu değerleme günleri. `}
            BIST 100 temettüsüz fiyat endeksidir. Geçmiş getiriler gelecek için gösterge değildir.
          </AppText>
          <AppText variant="caption" tone="muted">
            {query.data?.sources.join(' · ')}
          </AppText>
        </>
      ) : query.data ? (
        <AppText variant="footnote" tone="secondary">
          Karşılaştırma için yeterli güncel fon fiyatı yok.
        </AppText>
      ) : query.error ? (
        <QueryNotice query={query} />
      ) : (
        <SkeletonGroup label="Dönemsel kıyaslama yükleniyor">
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
