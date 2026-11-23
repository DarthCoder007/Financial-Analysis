import { router } from 'expo-router';
import { FlatList, Pressable, RefreshControl, StyleSheet, View } from 'react-native';

import type { Portfolio, PortfolioPosition, PortfolioTotal } from '@/api/client';
import { usePortfolio } from '@/api/hooks';
import { amount, codeOf, displayName, pct, quantity, signedAmount, unitCost } from '@/lib/format';
import { directionColors, RADAR_ICON, RADAR_WORD, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { DisclaimerLine } from './Screen';
import { PortfolioSkeleton } from './Skeleton';
import { AppText, Badge, Notice, PrimaryButton, QueryNotice } from './ui';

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
      onPress={() => router.push({ pathname: '/asset/[symbol]', params: { symbol } })}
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

function Total({ total, main }: { total: PortfolioTotal; main: boolean }) {
  const t = useTheme();
  const [, color] = directionColors(t, signDirection(total.pnl));
  const gain = `${signedAmount(total.pnl, total.currency)} · ${pct(total.pnl_ratio)}`;
  return main ? (
    <View style={{ gap: 2 }}>
      <AppText variant="caption" tone="muted">
        Toplam değer
      </AppText>
      <AppText variant="price" numeric numberOfLines={1} adjustsFontSizeToFit>
        {amount(total.value, total.currency)}
      </AppText>
      <AppText variant="callout" numeric color={color} style={{ fontWeight: '600' }}>
        {gain}
      </AppText>
    </View>
  ) : (
    <View style={styles.secondTotal}>
      <AppText variant="callout" numeric>
        {amount(total.value, total.currency)}
      </AppText>
      <AppText variant="footnote" numeric color={color} style={{ fontWeight: '600' }}>
        {gain}
      </AppText>
    </View>
  );
}

function Summary({ data }: { data: Portfolio }) {
  return (
    <View style={{ gap: space.md, paddingTop: space.sm, paddingBottom: space.md }}>
      {data.totals.map((total, i) => (
        <Total key={total.currency} total={total} main={i === 0} />
      ))}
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
        <RefreshControl refreshing={portfolio.isRefetching} onRefresh={() => void portfolio.refetch()} tintColor={t.textSecondary} />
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
        positions.length ? (
          <View style={{ marginTop: space.lg }}>
            <AppText variant="caption" tone="muted">
              Hisse fiyatları 15 dk gecikmeli olabilir. Komisyon, vergi ve temettü hesaba katılmaz; bölünme sonrası maliyeti siz
              güncelleyin.
            </AppText>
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
  secondTotal: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'baseline', columnGap: space.md },
});
