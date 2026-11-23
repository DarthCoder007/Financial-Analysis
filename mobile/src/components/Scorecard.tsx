import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { AuditStats, RadarPerformance } from '@/api/client';
import { useRadarPerformance } from '@/api/hooks';
import { calendarDay, nf, pct } from '@/lib/format';
import { AUDIT_REGIME_WORD, directionColors, SETUP_WORD, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { DaisyCorner } from './Botanical';
import { Icon } from './Icon';
import { AppText, Segmented } from './ui';

type Sessions = '5' | '10';
const HORIZONS: { value: Sessions; label: string }[] = [
  { value: '5', label: '5 gün' },
  { value: '10', label: '10 gün' },
];

const share = (ratio: number | null) => `%${nf((ratio ?? 0) * 100, 0)}`;

/** A share is only shown for enough signals; a small group says how many there are. */
function StatRow({ label, stats, unit = 'sinyal', returns = true }: { label: string; stats: AuditStats; unit?: string; returns?: boolean }) {
  const t = useTheme();
  const [, color] = directionColors(t, signDirection(stats.average_return));
  const count = stats.samples ? `${stats.samples} ${unit}` : 'Sonuç yok';
  const spoken = stats.sufficient
    ? `isabet yüzde ${nf((stats.hit_rate ?? 0) * 100, 0)}${returns ? `, ortalama getiri ${pct(stats.average_return, 1)}` : ''}`
    : stats.samples ? 'yetersiz veri' : '';
  return (
    <View style={styles.row} accessible accessibilityLabel={[label, count, spoken].filter(Boolean).join(', ')}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <AppText variant="footnote" tone="secondary">
          {label}
        </AppText>
        <AppText variant="caption" tone="muted" numeric>
          {count}
        </AppText>
      </View>
      {stats.sufficient ? (
        <View style={{ alignItems: 'flex-end' }}>
          <AppText variant="callout" numeric style={{ fontWeight: '600' }}>
            {`${share(stats.hit_rate)} isabet`}
          </AppText>
          {returns ? (
            <AppText variant="caption" numeric color={color}>
              {`Ort. ${pct(stats.average_return, 1)}`}
            </AppText>
          ) : null}
        </View>
      ) : stats.samples ? (
        <AppText variant="caption" tone="muted">
          Yetersiz veri
        </AppText>
      ) : null}
    </View>
  );
}

function GroupTitle({ children }: { children: string }) {
  return (
    <AppText variant="caption" tone="muted" style={{ paddingTop: space.sm }}>
      {children}
    </AppText>
  );
}

/** What is still open, in words: signals are judged only after their trading days are over. */
function pendingText(data: RadarPerformance): string | null {
  if (!data.pending_signals) return null;
  const next = data.next_result_on ? ` İlk sonuç en erken ${calendarDay(data.next_result_on)} kapanışında.` : '';
  return `${data.pending_signals} sinyalin 5 işlem günü henüz dolmadı.${next}`;
}

function summary(data: RadarPerformance): string {
  const all = data.horizons[0]?.overall;
  if (all?.sufficient) return `5 günde ${share(all.hit_rate)} isabet · ${all.samples} sinyal`;
  if (all?.samples) return `${all.samples} sonuç · henüz yetersiz veri`;
  return data.pending_signals ? `${data.pending_signals} sinyal sonuç bekliyor` : 'Henüz değerlendirilen sinyal yok';
}

function Details({ data }: { data: RadarPerformance }) {
  const [sessions, setSessions] = useState<Sessions>('5');
  const horizon = data.horizons.find((h) => String(h.sessions) === sessions);
  const reports = data.reports.find((h) => String(h.sessions) === sessions);
  const pending = pendingText(data);
  if (!horizon || !reports) return null;
  const regimes = horizon.by_regime.filter((r) => r.regime !== 'unknown' || r.stats.samples);
  return (
    <View style={{ gap: space.xs, paddingTop: space.md }}>
      <View style={{ alignItems: 'flex-start', paddingBottom: space.xs }}>
        <Segmented label="Değerlendirme süresi" options={HORIZONS} value={sessions} onChange={setSessions} />
      </View>
      {pending ? (
        <AppText variant="footnote" tone="secondary" numeric>
          {pending}
        </AppText>
      ) : null}
      <StatRow label="Tüm radar sinyalleri" stats={horizon.overall} />
      <GroupTitle>Kuruluma göre</GroupTitle>
      {horizon.by_setup.map((s) => (
        <StatRow key={s.setup} label={SETUP_WORD[s.setup]} stats={s.stats} />
      ))}
      <GroupTitle>Piyasa rejimine göre</GroupTitle>
      {regimes.map((r) => (
        <StatRow key={r.regime} label={AUDIT_REGIME_WORD[r.regime]} stats={r.stats} />
      ))}
      <GroupTitle>Yapay zeka analizleri</GroupTitle>
      <StatRow label="Baskın senaryonun gerçekleşmesi" stats={reports.overall} unit="rapor" returns={false} />
      <AppText variant="caption" tone="muted" style={{ paddingTop: space.sm }}>
        {`İsabet: fiyat, sinyalin yönünde kapandı. Getiri sinyal yönüne göredir; komisyon içermez. Oran en az ${data.min_samples} sonuçta gösterilir. Geçmiş sonuçlar geleceği göstermez.`}
      </AppText>
    </View>
  );
}

/** "Sinyal Karnesi": what happened after past signals. */
export function Scorecard() {
  const t = useTheme();
  const [open, setOpen] = useState(false);
  const { data } = useRadarPerformance();
  if (!data) return null; // the radar list itself reports connection problems
  return (
    <View style={[styles.card, { backgroundColor: t.surface, borderColor: t.border }]}>
      <DaisyCorner corner="bottomRight" size={88} />
      <Pressable
        onPress={() => setOpen((v) => !v)}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`Sinyal Karnesi. ${summary(data)}`}
        style={({ pressed }) => [styles.header, pressed && { opacity: 0.6 }]}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <AppText variant="headline">Sinyal Karnesi</AppText>
          <AppText variant="footnote" tone="muted" numeric>
            {summary(data)}
          </AppText>
        </View>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}>
          <Icon name="chevronDown" size={20} color={t.textMuted} />
        </View>
      </Pressable>
      {open ? <Details data={data} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.lg, paddingVertical: space.md, overflow: 'hidden' },
  header: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
});
