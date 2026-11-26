import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { AuditStats, RadarPerformance } from '@/api/client';
import { useRadarPerformance } from '@/api/hooks';
import { tx } from '@/i18n';
import { calendarDay, nf, pct, percent } from '@/lib/format';
import { AUDIT_REGIME_WORD, directionColors, SETUP_WORD, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { DaisyCorner } from './Botanical';
import { Icon } from './Icon';
import { AppText, Segmented } from './ui';

type Sessions = '5' | '10';
const HORIZONS = (): { value: Sessions; label: string }[] => [
  { value: '5', label: tx('5 gün', '5 days') },
  { value: '10', label: tx('10 gün', '10 days') },
];

const share = (ratio: number | null) => percent((ratio ?? 0) * 100, 0);

/** A share is only shown for enough signals; a small group says how many there are. */
function StatRow({ label, stats, unit, returns = true }: { label: string; stats: AuditStats; unit?: string; returns?: boolean }) {
  const t = useTheme();
  const [, color] = directionColors(t, signDirection(stats.average_return));
  const count = stats.samples ? `${stats.samples} ${unit ?? tx('sinyal', 'signals')}` : tx('Sonuç yok', 'No results');
  const spoken = stats.sufficient
    ? tx(
        `isabet yüzde ${nf((stats.hit_rate ?? 0) * 100, 0)}${returns ? `, ortalama getiri ${pct(stats.average_return, 1)}` : ''}`,
        `hit rate ${percent((stats.hit_rate ?? 0) * 100, 0)}${returns ? `, average return ${pct(stats.average_return, 1)}` : ''}`,
      )
    : stats.samples ? tx('yetersiz veri', 'not enough data') : '';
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
            {`${share(stats.hit_rate)} ${tx('isabet', 'hits')}`}
          </AppText>
          {returns ? (
            <AppText variant="caption" numeric color={color}>
              {`${tx('Ort.', 'Avg.')} ${pct(stats.average_return, 1)}`}
            </AppText>
          ) : null}
        </View>
      ) : stats.samples ? (
        <AppText variant="caption" tone="muted">
          {tx('Yetersiz veri', 'Not enough data')}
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
  const day = data.next_result_on ? calendarDay(data.next_result_on) : '';
  const next = data.next_result_on ? tx(` İlk sonuç en erken ${day} kapanışında.`, ` The first result comes at the ${day} close at the earliest.`) : '';
  return tx(`${data.pending_signals} sinyalin 5 işlem günü henüz dolmadı.${next}`, `${data.pending_signals} signals have not completed their 5 trading days yet.${next}`);
}

function summary(data: RadarPerformance): string {
  const all = data.horizons[0]?.overall;
  if (all?.sufficient) return tx(`5 günde ${share(all.hit_rate)} isabet · ${all.samples} sinyal`, `${share(all.hit_rate)} hits in 5 days · ${all.samples} signals`);
  if (all?.samples) return tx(`${all.samples} sonuç · henüz yetersiz veri`, `${all.samples} results · not enough data yet`);
  return data.pending_signals
    ? tx(`${data.pending_signals} sinyal sonuç bekliyor`, `${data.pending_signals} signals awaiting results`)
    : tx('Henüz değerlendirilen sinyal yok', 'No signals evaluated yet');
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
        <Segmented label={tx('Değerlendirme süresi', 'Evaluation period')} options={HORIZONS()} value={sessions} onChange={setSessions} />
      </View>
      {pending ? (
        <AppText variant="footnote" tone="secondary" numeric>
          {pending}
        </AppText>
      ) : null}
      <StatRow label={tx('Tüm radar sinyalleri', 'All radar signals')} stats={horizon.overall} />
      <GroupTitle>{tx('Kuruluma göre', 'By setup')}</GroupTitle>
      {horizon.by_setup.map((s) => (
        <StatRow key={s.setup} label={SETUP_WORD[s.setup]} stats={s.stats} />
      ))}
      <GroupTitle>{tx('Piyasa rejimine göre', 'By market regime')}</GroupTitle>
      {regimes.map((r) => (
        <StatRow key={r.regime} label={AUDIT_REGIME_WORD[r.regime]} stats={r.stats} />
      ))}
      <GroupTitle>{tx('Yapay zeka analizleri', 'AI analyses')}</GroupTitle>
      <StatRow label={tx('Baskın senaryonun gerçekleşmesi', 'Main scenario came true')} stats={reports.overall} unit={tx('rapor', 'reports')} returns={false} />
      <AppText variant="caption" tone="muted" style={{ paddingTop: space.sm }}>
        {tx(
          `İsabet: fiyat, sinyalin yönünde kapandı. Getiri sinyal yönüne göredir; komisyon içermez. Oran en az ${data.min_samples} sonuçta gösterilir. Geçmiş sonuçlar geleceği göstermez.`,
          `Hit: the price closed in the direction of the signal. Return is measured in the signal's direction, without commission. A rate is shown from ${data.min_samples} results. Past results do not show the future.`,
        )}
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
        accessibilityLabel={`${tx('Sinyal Karnesi', 'Signal Scorecard')}. ${summary(data)}`}
        style={({ pressed }) => [styles.header, pressed && { opacity: 0.6 }]}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <AppText variant="headline">{tx('Sinyal Karnesi', 'Signal Scorecard')}</AppText>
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

const SHORT_HORIZONS = () =>
  [
    { sessions: 5, label: tx('Haftalık', 'Weekly'), span: tx('5 işlem günü', '5 trading days') },
    { sessions: 10, label: tx('2 haftalık', '2 weeks'), span: tx('10 işlem günü', '10 trading days') },
  ] as const;

/**
 * "Sinyal Doğruluk Karnesi": the compact form of the scorecard for the home screen. Closed, one line with both horizons;
 * open, one row per horizon and a link to the full scorecard on the radar tab. It reuses the radar's own request.
 */
export function SignalScorecard() {
  const t = useTheme();
  const [open, setOpen] = useState(false);
  const { data } = useRadarPerformance();
  if (!data) return null;
  const rows = SHORT_HORIZONS().map((h) => ({ ...h, stats: data.horizons.find((x) => x.sessions === h.sessions)?.overall }));
  const line = rows.map((r) => `${r.label} ${r.stats?.sufficient ? share(r.stats.hit_rate) : '—'}`).join(' · ');
  return (
    <View style={[styles.compact, { backgroundColor: t.surface, borderColor: t.border, borderRadius: t.cardRadius }]}>
      <Pressable
        onPress={() => setOpen((v) => !v)}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={tx(
          `Sinyal Doğruluk Karnesi. İsabet: ${line.replace(/—/g, 'yetersiz veri')}`,
          `Signal Accuracy Scorecard. Hit rate: ${line.replace(/—/g, 'not enough data')}`,
        )}
        style={({ pressed }) => [styles.header, pressed && { opacity: 0.6 }]}>
        <Icon name="check" size={16} color={t.accent} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText variant="callout" style={{ fontWeight: '600' }} numberOfLines={1}>
            {tx('Sinyal Doğruluk Karnesi', 'Signal Accuracy Scorecard')}
          </AppText>
          <AppText variant="caption" tone="muted" numeric numberOfLines={1}>
            {`${tx('İsabet', 'Hit rate')} · ${line}`}
          </AppText>
        </View>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}>
          <Icon name="chevronDown" size={18} color={t.textMuted} />
        </View>
      </Pressable>
      {open ? (
        <View style={{ gap: space.xs, paddingBottom: space.sm }}>
          {rows.map((r) => (r.stats ? <StatRow key={r.sessions} label={`${r.label} · ${r.span}`} stats={r.stats} /> : null))}
          <AppText variant="caption" tone="muted">
            {tx(
              `Radar sinyallerinden kaçında fiyatın, süre sonunda sinyal yönünde kapandığı. Oran en az ${data.min_samples} sonuçta gösterilir; geçmiş sonuçlar geleceği göstermez.`,
              `How many radar signals saw the price close in their direction at the end of the period. A rate is shown from ${data.min_samples} results; past results do not show the future.`,
            )}
          </AppText>
          <Pressable onPress={() => router.navigate('/radar')} accessibilityRole="link" style={({ pressed }) => [styles.more, pressed && { opacity: 0.6 }]}>
            <AppText variant="footnote" color={t.accent} style={{ fontWeight: '600' }}>
              {tx('Ayrıntılı karne Radar’da', 'Full scorecard on Radar')}
            </AppText>
            <Icon name="chevronRight" size={14} color={t.accent} />
          </Pressable>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.lg, paddingVertical: space.md, overflow: 'hidden' },
  header: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
  compact: { borderWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.lg, paddingVertical: space.xs, overflow: 'hidden' },
  more: { flexDirection: 'row', alignItems: 'center', gap: 4, minHeight: 44, alignSelf: 'flex-start' },
});
