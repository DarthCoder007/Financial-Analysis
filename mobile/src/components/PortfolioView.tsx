import { router } from 'expo-router';
import { useState } from 'react';
import { FlatList, Pressable, RefreshControl, StyleSheet, View } from 'react-native';

import type { FxRate, PerformanceBook, PnlPeriod, Portfolio, PortfolioPosition, PortfolioTotal } from '@/api/client';
import { usePortfolio, usePortfolioPerformance, useTransactions } from '@/api/hooks';
import { amount, calendarDay, codeOf, displayName, nf, pct, quantity, signedAmount, unitCost } from '@/lib/format';
import { directionColors, RADAR_ICON, RADAR_WORD, signDirection } from '@/lib/labels';
import { bookFor } from '@/lib/pnl';
import { type BalanceCurrency, useSettings, useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { DaisyBouquet } from './Botanical';
import { DisclaimerLine } from './Screen';
import { PortfolioSkeleton } from './Skeleton';
import { AppText, Badge, Card, Notice, PrimaryButton, QueryNotice, Segmented } from './ui';

const addPosition = () => router.push('/position');

function Badges({ position }: { position: PortfolioPosition }) {
  const t = useTheme();
  const { new_radar: radar, negative_kap: kap } = position;
  if (!radar && !kap) return null;
  const [, text, soft] = directionColors(t, radar?.direction ?? 'neutral');
  return (
    <View style={styles.badges}>
      {kap ? <Badge icon="alert" label="Olumsuz KAP" color={t.warnText} background={t.warnSoft} /> : null}
      {radar ? <Badge icon={RADAR_ICON[radar.direction]} label="Yeni radar" color={text} background={soft} /> : null}
    </View>
  );
}

function PositionRow({ position }: { position: PortfolioPosition }) {
  const t = useTheme();
  const { symbol, currency, pnl } = position;
  const code = codeOf(symbol);
  const [, pnlColor] = directionColors(t, signDirection(pnl));
  const holding = `${quantity(position.quantity)} adet · ${unitCost(position.average_cost, currency)}`;
  const label = [
    code,
    displayName(position.name, code),
    holding,
    pnl === null ? 'fiyat alınamadı' : `değer ${amount(position.value, currency)}, kâr zarar ${signedAmount(pnl, currency)}, ${pct(position.pnl_ratio)}`,
    position.negative_kap ? 'olumsuz KAP bildirimi' : '',
    position.new_radar ? `yeni radar sinyali, ${RADAR_WORD[position.new_radar.direction]}` : '',
  ];
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/holding', params: { symbol } })}
      accessibilityRole="button"
      accessibilityLabel={label.filter(Boolean).join(', ')}
      style={({ pressed }) => [styles.row, { borderBottomColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <View style={styles.rowTop}>
        <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
          <AppText variant="headline">{code}</AppText>
          <AppText variant="footnote" tone="muted" numeric>
            {holding}
          </AppText>
        </View>
        <View style={{ alignItems: 'flex-end', gap: 3 }}>
          {position.value === null ? (
            <AppText variant="footnote" tone="muted">
              {position.quote_error === 'SYMBOL_NOT_FOUND' ? 'Veri yok' : 'Fiyat alınamadı'}
            </AppText>
          ) : (
            <>
              <AppText variant="headline" numeric>
                {amount(position.value, currency)}
              </AppText>
              <AppText variant="footnote" numeric color={pnlColor} style={{ fontWeight: '600' }}>
                {pct(position.pnl_ratio)}
              </AppText>
              <AppText variant="caption" numeric color={pnlColor}>
                {signedAmount(pnl, currency)}
              </AppText>
            </>
          )}
        </View>
      </View>
      <Badges position={position} />
    </Pressable>
  );
}

function Gain({ total, small }: { total: PortfolioTotal; small?: boolean }) {
  const t = useTheme();
  const [, color] = directionColors(t, signDirection(total.pnl));
  return (
    <AppText variant={small ? 'footnote' : 'callout'} numeric color={color} style={{ fontWeight: '600' }}>
      {`${signedAmount(total.pnl, total.currency)} · ${pct(total.pnl_ratio)}`}
    </AppText>
  );
}

const PERIODS: { value: PnlPeriod; label: string }[] = [
  { value: 'day', label: 'Günlük' },
  { value: 'week', label: 'Haftalık' },
  { value: 'month', label: 'Aylık' },
  { value: 'total', label: 'Toplam' },
];
const PERIOD_SPAN: Record<PnlPeriod, string> = {
  day: 'Son kapanışın bir önceki kapanışa göre farkı',
  week: 'Son 7 günde',
  month: 'Son 30 günde',
  total: 'Ortalama maliyete göre',
};

/** What the period line covers, in words; numbers only from the server. */
function periodNote(period: PnlPeriod, book: PerformanceBook | undefined): string {
  const p = book?.periods.find((x) => x.period === period);
  if (period === 'total' || !p) return PERIOD_SPAN[period];
  if (!p.positions) return 'Bu dönem için fiyat geçmişi yok.';
  const since = p.since && period !== 'day' ? ` (${calendarDay(p.since)} kapanışından beri)` : '';
  const entered = p.entered ? ` · ${p.entered} varlık dönem içinde alındı; alış fiyatından itibaren sayılır` : '';
  return `${PERIOD_SPAN[period]}${since}; alım, satım ve temettüler ayrıştırıldı${entered}.`;
}

/** Value now and the profit/loss of the chosen period. "Toplam" is the same number as the rows below. */
function MainTotal({ total, book }: { total: PortfolioTotal; book?: PerformanceBook }) {
  const t = useTheme();
  const [period, setPeriod] = useState<PnlPeriod>('day');
  const shown = period === 'total' || !book ? total : book.periods.find((p) => p.period === period);
  const pnl = shown?.pnl ?? null;
  const ratio = shown?.pnl_ratio ?? null;
  const [, color, soft] = directionColors(t, signDirection(pnl));
  const label = book ? (PERIODS.find((p) => p.value === period)?.label ?? '') : 'Toplam';
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="price" numeric numberOfLines={1} adjustsFontSizeToFit>
        {amount(total.value, total.currency)}
      </AppText>
      {book ? <Segmented label="Kâr zarar dönemi" options={PERIODS} value={period} onChange={setPeriod} fill /> : null}
      <View
        accessible
        accessibilityLabel={`${label} net kâr zarar ${signedAmount(pnl, total.currency)}, ${pct(ratio)}`}
        style={[styles.gain, { backgroundColor: soft }]}>
        <AppText variant="caption" tone="secondary">
          {`${label} net kâr/zarar`}
        </AppText>
        <View style={styles.partValues}>
          <AppText variant="title" numeric color={color}>
            {signedAmount(pnl, total.currency)}
          </AppText>
          <AppText variant="callout" numeric color={color} style={{ fontWeight: '600' }}>
            {pct(ratio)}
          </AppText>
        </View>
      </View>
      {book ? (
        <AppText variant="caption" tone="muted">
          {periodNote(period, book)}
        </AppText>
      ) : null}
    </View>
  );
}

const currencyName = (currency: string) => `${currency === 'TRY' ? 'TL' : currency} varlıklar`;

function PartTotal({ total }: { total: PortfolioTotal }) {
  return (
    <View style={styles.part}>
      <AppText variant="footnote" tone="secondary" style={{ flexGrow: 1 }}>
        {currencyName(total.currency)}
      </AppText>
      <View style={styles.partValues}>
        <AppText variant="callout" numeric>
          {amount(total.value, total.currency)}
        </AppText>
        <Gain total={total} small />
      </View>
    </View>
  );
}

const BALANCES: { value: BalanceCurrency; label: string }[] = [
  { value: 'TRY', label: 'TL' },
  { value: 'USD', label: 'USD' },
];

function RateNote({ fx, unconverted }: { fx: FxRate; unconverted: number }) {
  return (
    <AppText variant="caption" tone="muted">
      {`1 $ = ${nf(fx.rate, 4)} ₺ · ${fx.source} döviz alış, ${calendarDay(fx.date)}. Maliyet de bu kurla çevrilir; kâr/zarar kur farkını içermez.`}
      {unconverted ? ` ${unconverted} varlık başka para biriminde, bu toplama katılmadı.` : ''}
    </AppText>
  );
}

function Totals({ data }: { data: Portfolio }) {
  const { balance, setBalance } = useSettings();
  const { data: perf } = usePortfolioPerformance();
  const { totals, fx } = data;
  const combined = data.combined.find((c) => c.currency === balance);
  // One currency, shown in that currency: nothing is converted.
  const converted = totals.length > 1 || totals[0]?.currency !== balance;
  const [first, ...others] = totals;
  if (!first) return null;
  return (
    <View style={{ gap: space.sm }}>
      <View style={styles.totalHead}>
        <AppText variant="caption" tone="muted" style={{ flex: 1 }}>
          {combined || totals.length === 1 ? 'Toplam bakiye' : currencyName(first.currency)}
        </AppText>
        {combined ? <Segmented label="Toplam bakiyenin para birimi" options={BALANCES} value={balance} onChange={setBalance} /> : null}
      </View>
      {combined && fx ? (
        <>
          <MainTotal total={combined} book={bookFor(perf, combined.currency)} />
          {converted ? (
            <>
              {totals.map((total) => (
                <PartTotal key={total.currency} total={total} />
              ))}
              <RateNote fx={fx} unconverted={data.unconverted} />
            </>
          ) : null}
        </>
      ) : (
        <>
          <MainTotal total={first} book={bookFor(perf, first.currency)} />
          {others.map((total) => (
            <PartTotal key={total.currency} total={total} />
          ))}
          {converted ? (
            <AppText variant="caption" tone="muted">
              TCMB kuru alınamadı; tutarlar kendi para biriminde gösteriliyor.
            </AppText>
          ) : null}
        </>
      )}
    </View>
  );
}

function Summary({ data }: { data: Portfolio }) {
  return (
    <View style={{ gap: space.md, paddingTop: space.sm, paddingBottom: space.md }}>
      <Card style={{ gap: space.md }}>
        <Totals data={data} />
      </Card>
      <DisclaimerLine text={data.disclaimer} />
      {data.unpriced ? (
        <Notice
          title="Bazı fiyatlar alınamadı"
          message={`${data.unpriced} varlık toplamlara katılmadı. Aşağı çekerek yenileyebilirsiniz.`}
        />
      ) : null}
    </View>
  );
}

/** Realised results, and the assets that were sold completely: their log would be out of reach otherwise. */
function Realized({ held }: { held: ReadonlySet<string> }) {
  const t = useTheme();
  const { data: log } = useTransactions();
  if (!log?.count) return null;
  const closed = [...new Set(log.transactions.map((x) => x.symbol))].filter((s) => !held.has(s)).sort();
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="caption" tone="muted">
        Gerçekleşen
      </AppText>
      {log.totals.map((total) => (
        <View key={total.currency} style={styles.part}>
          <AppText variant="callout" numeric color={directionColors(t, signDirection(total.realized_pnl))[1]} style={{ flexGrow: 1, fontWeight: '600' }}>
            {signedAmount(total.realized_pnl, total.currency)}
          </AppText>
          <AppText variant="footnote" tone="secondary" numeric>
            {`Temettü ${amount(total.dividends, total.currency)}`}
          </AppText>
        </View>
      ))}
      {closed.map((symbol) => (
        <Pressable
          key={symbol}
          onPress={() => router.push({ pathname: '/holding', params: { symbol } })}
          accessibilityRole="button"
          accessibilityLabel={`${codeOf(symbol)}, kapanan pozisyon, işlemleri gör`}
          style={({ pressed }) => [styles.closed, { borderTopColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
          <AppText variant="callout" style={{ flex: 1, fontWeight: '600' }}>
            {codeOf(symbol)}
          </AppText>
          <AppText variant="footnote" tone="muted">
            Kapanan pozisyon
          </AppText>
        </Pressable>
      ))}
    </View>
  );
}

export function PortfolioView() {
  const t = useTheme();
  const portfolio = usePortfolio();
  const data = portfolio.data;
  const positions = data?.positions ?? [];
  return (
    <FlatList
      data={positions}
      keyExtractor={(p) => p.symbol}
      contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl, flexGrow: 1 }}
      refreshControl={
        <RefreshControl refreshing={portfolio.isRefetching} onRefresh={() => void portfolio.refetch()} tintColor={t.accent} colors={[t.accent]} />
      }
      renderItem={({ item }) => <PositionRow position={item} />}
      ListHeaderComponent={
        <View style={{ gap: space.md }}>
          {portfolio.error ? <QueryNotice query={portfolio} /> : null}
          {data && positions.length ? <Summary data={data} /> : null}
        </View>
      }
      ListEmptyComponent={
        portfolio.isPending ? (
          <PortfolioSkeleton />
        ) : !data ? undefined : (
          <View style={{ paddingTop: space.lg, gap: space.xl }}>
            <DaisyBouquet align="flex-start" />
            <View style={{ gap: space.xs }}>
              <AppText variant="title">Portföyünüzü oluşturun</AppText>
              <AppText variant="footnote" tone="secondary">
                Adet ve ortalama maliyetinizi girin; güncel değeri ve kâr/zararı buradan izleyin.
              </AppText>
            </View>
            <PrimaryButton label="Varlık ekle" onPress={addPosition} />
          </View>
        )
      }
      ListFooterComponent={
        data ? (
          <View style={{ gap: space.lg, paddingTop: positions.length ? space.lg : 0 }}>
            <Realized held={new Set(positions.map((p) => p.symbol))} />
            {positions.length ? (
              <AppText variant="caption" tone="muted">
                Hisse fiyatları 15 dk gecikmeli olabilir. Kâr/zarar açık pozisyonlar içindir; satış ve temettüleri görmek için varlığa
                dokunun. Komisyon ve vergi hesaba katılmaz; bölünme sonrası maliyeti siz güncelleyin.
              </AppText>
            ) : null}
          </View>
        ) : undefined
      }
    />
  );
}

const styles = StyleSheet.create({
  row: { borderBottomWidth: StyleSheet.hairlineWidth, minHeight: 76, paddingVertical: space.lg, gap: space.sm, justifyContent: 'center' },
  rowTop: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  gain: { borderRadius: radius.md, paddingHorizontal: space.md, paddingVertical: space.sm, gap: 2 },
  totalHead: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
  closed: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44, borderTopWidth: StyleSheet.hairlineWidth },
  part: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'baseline', columnGap: space.md },
  partValues: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'baseline', columnGap: space.sm },
});
