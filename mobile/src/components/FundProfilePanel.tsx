import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import type { FundProfile } from '@/api/client';
import { errorCode } from '@/api/errors';
import { useFundProfile } from '@/api/hooks';
import { tx } from '@/i18n';
import { compactAmount, displayName, nf, percent, shortDate } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { ShareBar } from './charts';
import { Bone, SkeletonGroup } from './Skeleton';
import { AppText, QueryNotice } from './ui';

const RISK_STEPS = [1, 2, 3, 4, 5, 6, 7];

function share(weight: number): string {
  return weight > 0 && weight < 0.001 ? `<${percent(0.1, 1)}` : `${weight < 0 ? '−' : ''}${percent(Math.abs(weight) * 100, 1)}`;
}

function Allocation({ shares }: { shares: NonNullable<FundProfile['allocation']> }) {
  const t = useTheme();
  const color = (i: number) => t.shares[Math.min(i, t.shares.length - 1)] ?? t.neutral;
  return (
    <View style={{ gap: space.md }}>
      <ShareBar
        parts={shares.map((s, i) => ({ key: s.kind, value: s.weight, color: color(i) })).filter((p) => p.value > 0)}
      />
      <View style={{ gap: space.sm }}>
        {shares.map((s, i) => (
          <View key={s.kind} accessible accessibilityLabel={`${s.label} ${share(s.weight)}`} style={styles.legend}>
            <View style={[styles.swatch, { backgroundColor: s.weight > 0 ? color(i) : 'transparent', borderColor: color(i) }]} />
            <AppText variant="footnote" tone="secondary" style={{ flex: 1 }}>
              {s.label}
            </AppText>
            <AppText variant="footnote" numeric style={{ fontWeight: '600' }}>
              {share(s.weight)}
            </AppText>
          </View>
        ))}
      </View>
    </View>
  );
}

function Row({ label, value, children }: { label: string; value: string; children?: ReactNode }) {
  const t = useTheme();
  return (
    <View accessible accessibilityLabel={`${label}: ${value}`} style={[styles.row, { borderBottomColor: t.border }]}>
      <AppText variant="footnote" tone="secondary">
        {label}
      </AppText>
      <View style={styles.value}>
        {children}
        <AppText variant="callout" numeric style={{ fontWeight: '600', textAlign: 'right', flexShrink: 1 }}>
          {value}
        </AppText>
      </View>
    </View>
  );
}

/** Seven steps in one neutral colour: the published scale, not a verdict. */
function RiskScale({ risk }: { risk: number }) {
  const t = useTheme();
  return (
    <View aria-hidden style={styles.risk}>
      {RISK_STEPS.map((step) => (
        <View
          key={step}
          style={[styles.riskStep, step <= risk ? { backgroundColor: t.accent, borderColor: t.accent } : { borderColor: t.neutral }]}
        />
      ))}
    </View>
  );
}

function Values({ data }: { data: FundProfile }) {
  const none = tx('Veri yok', 'No data');
  return (
    <>
      {data.allocation ? (
        <Allocation shares={data.allocation} />
      ) : (
        <AppText variant="footnote" tone="secondary">
          {tx('Varlık dağılımı şu an yayımlanmıyor.', 'The asset allocation is not published right now.')}
        </AppText>
      )}
      <View>
        <Row label={tx('Risk değeri', 'Risk score')} value={data.risk === null ? none : `${data.risk} / 7`}>
          {data.risk === null ? null : <RiskScale risk={data.risk} />}
        </Row>
        <Row label={tx('Kurucu', 'Manager')} value={data.founder === null ? none : displayName(data.founder, none)} />
        <Row label={tx('Kategori', 'Category')} value={data.category ?? none} />
        <Row label={tx('Fon büyüklüğü', 'Fund size')} value={data.size === null ? none : compactAmount(data.size, data.currency)} />
        <Row label={tx('Yatırımcı sayısı', 'Investors')} value={data.investors === null ? none : nf(data.investors, 0)} />
      </View>
      <AppText variant="caption" tone="muted">
        {data.source} · {shortDate(data.fetched_at)} · {tx('Kurucu, fon unvanından alınır.', "The manager is taken from the fund's name.")}
      </AppText>
    </>
  );
}

/** What TEFAS publishes about a fund; mounted (and loaded) when its section is opened. */
export function FundProfilePanel({ symbol }: { symbol: string }) {
  const query = useFundProfile(symbol);
  if (query.data) return <Values data={query.data} />;
  if (errorCode(query.error) === 'SYMBOL_NOT_FOUND') {
    return (
      <AppText variant="footnote" tone="secondary">
        {tx('Bu fon için künye yayımlanmıyor.', 'No profile is published for this fund.')}
      </AppText>
    );
  }
  if (query.error) return <QueryNotice query={query} />;
  return (
    <SkeletonGroup label={tx('Fon künyesi yükleniyor', 'Loading fund profile')}>
      <View style={{ gap: space.lg }}>
        <Bone width="100%" height={10} />
        {[0, 1, 2, 3].map((i) => (
          <View key={i} style={styles.bone}>
            <Bone width={112} height={14} />
            <Bone width={72} height={14} />
          </View>
        ))}
      </View>
    </SkeletonGroup>
  );
}

/**
 * Where a stock shows its traded volume: TEFAS publishes no daily trading volume for a fund, so
 * the fund's size and number of investors stand in its place (same source as the profile).
 */
export function FundSizeCard({ symbol }: { symbol: string }) {
  const t = useTheme();
  const query = useFundProfile(symbol);
  const data = query.data;
  if (errorCode(query.error) === 'SYMBOL_NOT_FOUND') return null;
  const size = data?.size == null ? tx('Veri yok', 'No data') : compactAmount(data.size, data.currency);
  const investors = data?.investors == null ? tx('Veri yok', 'No data') : nf(data.investors, 0);
  return (
    <View
      accessible
      accessibilityLabel={
        data ? tx(`Fon büyüklüğü ${size}, yatırımcı sayısı ${investors}`, `Fund size ${size}, investors ${investors}`) : tx('Fon büyüklüğü yükleniyor', 'Loading fund size')
      }
      style={[styles.sizeCard, { backgroundColor: t.surface, borderColor: t.border }]}>
      <View style={styles.sizeCell}>
        <AppText variant="caption" tone="muted">
          {tx('Fon büyüklüğü', 'Fund size')}
        </AppText>
        {data ? (
          <AppText variant="headline" numeric numberOfLines={1}>
            {size}
          </AppText>
        ) : (
          <Bone width={96} height={18} />
        )}
      </View>
      <View style={[styles.sizeDivider, { backgroundColor: t.border }]} />
      <View style={styles.sizeCell}>
        <AppText variant="caption" tone="muted">
          {tx('Yatırımcı sayısı', 'Investors')}
        </AppText>
        {data ? (
          <AppText variant="headline" numeric numberOfLines={1}>
            {investors}
          </AppText>
        ) : (
          <Bone width={72} height={18} />
        )}
      </View>
      {query.error && !data ? (
        <View style={{ flexBasis: '100%' }}>
          <QueryNotice query={query} />
        </View>
      ) : null}
      <AppText variant="caption" tone="muted" style={{ flexBasis: '100%' }}>
        {tx('Fonlarda borsadaki gibi günlük işlem hacmi yayımlanmaz.', 'Funds publish no daily trading volume as exchanges do.')}
        {data ? ` TEFAS · ${shortDate(data.fetched_at)}` : ''}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  legend: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  swatch: { width: 10, height: 10, borderRadius: 3, borderWidth: 1 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.lg,
    paddingVertical: space.sm + 2,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  value: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'flex-end', gap: space.md },
  risk: { flexDirection: 'row', gap: 3 },
  riskStep: { width: 10, height: 10, borderRadius: 3, borderWidth: 1 },
  bone: { flexDirection: 'row', justifyContent: 'space-between' },
  sizeCard: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    rowGap: space.sm,
    padding: space.lg,
    borderRadius: 16,
    borderWidth: StyleSheet.hairlineWidth,
  },
  sizeCell: { flex: 1, minWidth: 0, gap: 2 },
  sizeDivider: { width: StyleSheet.hairlineWidth, alignSelf: 'stretch', marginHorizontal: space.lg },
});
