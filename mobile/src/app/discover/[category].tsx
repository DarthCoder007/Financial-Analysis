import { Redirect, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import type { DirectoryNotice } from '@/api/client';
import { type DirectoryCategory, type DirectoryMarket, type TrendFilter, useDebounced, useDirectory } from '@/api/hooks';
import { DirectoryRow } from '@/components/DirectoryRow';
import { Icon } from '@/components/Icon';
import { BackHeader, DisclaimerLine, Screen } from '@/components/Screen';
import { DirectorySkeleton } from '@/components/Skeleton';
import { AppText, CenterState, Chip, IconButton, QueryNotice, Segmented } from '@/components/ui';
import { localized, tx } from '@/i18n';
import { nf } from '@/lib/format';
import { DIRECTORY_TREND_WORD, TREND_NOTE } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

type Category = Exclude<DirectoryCategory, 'fx'>;
type MarketChoice = DirectoryMarket | 'all';

const TITLES = localized<Record<Category, string>>({
  tr: { stocks: 'Hisseler', funds: 'Fonlar', leveraged: 'Kaldıraçlı İşlemler' },
  en: { stocks: 'Stocks', funds: 'Funds', leveraged: 'Leveraged' },
});
const PLACEHOLDERS = localized<Record<Category, string>>({
  tr: { stocks: 'Hisse kodu veya şirket ara', funds: 'Fon kodu veya adı ara', leveraged: 'ETF kodu veya adı ara' },
  en: { stocks: 'Search stock code or company', funds: 'Search fund code or name', leveraged: 'Search ETF code or name' },
});
const FOOTERS = localized<Record<Category, string>>({
  tr: {
    stocks: 'BIST 15 dk gecikmeli · ABD fiyatları gecikebilir',
    funds: 'Fon fiyatları TEFAS’ta günde bir kez açıklanır',
    leveraged: 'ABD fiyatları gecikebilir',
  },
  en: {
    stocks: 'BIST 15 min delayed · US prices may be delayed',
    funds: 'Fund prices are published on TEFAS once a day',
    leveraged: 'US prices may be delayed',
  },
});
const MARKETS = (): { value: MarketChoice; label: string }[] => [
  { value: 'all', label: tx('Tümü', 'All') },
  { value: 'bist', label: 'BIST' },
  { value: 'us', label: tx('ABD', 'US') },
];
const TRENDS = (): { value: TrendFilter; label: string }[] => [
  { value: 'all', label: tx('Tümü', 'All') },
  { value: 'bullish', label: DIRECTORY_TREND_WORD.bullish },
  { value: 'sideways', label: DIRECTORY_TREND_WORD.sideways },
  { value: 'bearish', label: DIRECTORY_TREND_WORD.bearish },
];

function isCategory(value: string | undefined): value is Category {
  return value === 'stocks' || value === 'funds' || value === 'leveraged';
}

export default function DiscoverScreen() {
  const { category } = useLocalSearchParams<{ category: string }>();
  if (category === 'fx') return <Redirect href="/currencies" />;
  if (!isCategory(category)) return <Redirect href="/" />;
  return <Directory key={category} category={category} />;
}

/** A risk is always shown in full; other information opens with a tap. */
function NoticeCard({ notice, expanded }: { notice: DirectoryNotice; expanded: boolean }) {
  const t = useTheme();
  const risk = notice.kind === 'risk';
  const [opened, setOpened] = useState(false);
  const fixed = risk || expanded;
  const open = fixed || opened;
  return (
    <Pressable
      onPress={() => setOpened((v) => !v)}
      disabled={fixed}
      accessibilityRole={fixed ? 'text' : 'button'}
      accessibilityState={fixed ? undefined : { expanded: open }}
      accessibilityLabel={`${notice.title}. ${notice.text}`}
      style={[styles.notice, { backgroundColor: risk ? t.warnSoft : t.surface, borderColor: risk ? 'transparent' : t.border }]}>
      <View style={{ paddingTop: 1 }}>
        <Icon name={risk ? 'alert' : 'info'} size={18} color={risk ? t.warn : t.textSecondary} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" color={risk ? t.warnText : t.text} style={{ fontWeight: '600' }}>
          {notice.title}
        </AppText>
        <AppText variant="footnote" tone="secondary" numberOfLines={open ? undefined : 2}>
          {notice.text}
        </AppText>
      </View>
      {fixed ? null : (
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}>
          <Icon name="chevronDown" size={18} color={t.textMuted} />
        </View>
      )}
    </Pressable>
  );
}

function Directory({ category }: { category: Category }) {
  const t = useTheme();
  const [trend, setTrend] = useState<TrendFilter>('all');
  const [choice, setChoice] = useState<MarketChoice>('all');
  const [query, setQuery] = useState('');
  const q = useDebounced(query.trim());
  const market = category !== 'funds' && choice !== 'all' ? choice : undefined;
  const list = useDirectory({ category, market, trend, q });

  const pages = list.data?.pages;
  const first = pages?.[0];
  const last = pages?.[pages.length - 1];
  // Prices move between two pages: an asset can turn up on both.
  const items = useMemo(() => {
    const all = pages?.flatMap((p) => p.items) ?? [];
    return [...new Map(all.map((i) => [i.symbol, i])).values()];
  }, [pages]);
  const scanning = trend !== 'all' && last && last.coverage.known < last.coverage.total;
  const informative = category === 'leveraged' && choice === 'bist';

  return (
    <Screen>
      <BackHeader title={TITLES[category]} subtitle={last && !informative ? tx(`${nf(last.total_items, 0)} varlık`, `${nf(last.total_items, 0)} assets`) : undefined} />
      <View style={{ paddingHorizontal: space.xl, gap: space.md, paddingBottom: space.md }}>
        <View style={[styles.search, { backgroundColor: t.surface, borderColor: t.border }]}>
          <Icon name="search" size={18} color={t.textMuted} />
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder={PLACEHOLDERS[category]}
            placeholderTextColor={t.textMuted}
            accessibilityLabel={PLACEHOLDERS[category]}
            autoCorrect={false}
            autoCapitalize="none"
            returnKeyType="search"
            maxLength={64}
            style={[styles.searchInput, { color: t.text }]}
          />
          {query ? <IconButton icon="close" size={16} label={tx('Aramayı temizle', 'Clear search')} onPress={() => setQuery('')} /> : null}
        </View>
        {category !== 'funds' ? <Segmented label={tx('Piyasa', 'Market')} options={MARKETS()} value={choice} onChange={setChoice} fill /> : null}
      </View>
      <View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={styles.chips}>
          {TRENDS().map((f) => (
            <Chip key={f.value} label={f.label} selected={trend === f.value} onPress={() => setTrend(f.value)} />
          ))}
        </ScrollView>
      </View>
      <FlatList
        key={`${trend}-${choice}-${q}`} // another list starts at its top
        data={items}
        keyExtractor={(i) => i.symbol}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl, flexGrow: 1 }}
        renderItem={({ item }) => <DirectoryRow item={item} />}
        onEndReachedThreshold={0.6}
        onEndReached={() => {
          if (list.hasNextPage && !list.isFetching) void list.fetchNextPage();
        }}
        refreshControl={
          <RefreshControl
            refreshing={list.isRefetching && !list.isFetchingNextPage && !scanning}
            onRefresh={() => void list.refetch()}
            tintColor={t.accent} colors={[t.accent]}
          />
        }
        ListHeaderComponent={
          <View style={{ gap: space.md, paddingBottom: space.xs }}>
            <DisclaimerLine text={first?.disclaimer} />
            {first?.notices.map((n) => <NoticeCard key={n.title} notice={n} expanded={informative} />)}
            {first && !informative ? (
              <AppText variant="caption" tone="muted">
                {TREND_NOTE()}
              </AppText>
            ) : null}
            {list.error ? <QueryNotice query={list} /> : null}
            {scanning ? (
              <AppText variant="caption" tone="secondary" accessibilityLiveRegion="polite">
                {tx('Piyasa taranıyor', 'Scanning the market')}: {nf(last.coverage.known, 0)} / {nf(last.coverage.total, 0)}
              </AppText>
            ) : null}
          </View>
        }
        ListEmptyComponent={
          list.isPending ? (
            <DirectorySkeleton />
          ) : !list.data || informative || scanning ? undefined : (
            <CenterState
              title={tx('Sonuç yok', 'No results')}
              message={q ? tx('Başka bir kod veya ad deneyin.', 'Try another code or name.') : tx('Bu filtrede varlık yok.', 'No assets in this filter.')}
            />
          )
        }
        ListFooterComponent={
          list.isFetchingNextPage ? (
            <View accessible accessibilityRole="progressbar" accessibilityLabel={tx('Devamı yükleniyor', 'Loading more')} style={{ paddingVertical: space.xl }}>
              <ActivityIndicator color={t.accent} />
            </View>
          ) : items.length && !list.hasNextPage ? (
            <AppText variant="caption" tone="muted" style={{ marginTop: space.lg }}>
              {FOOTERS[category]}
            </AppText>
          ) : undefined
        }
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  search: {
    height: 46,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: space.md,
    gap: space.sm,
  },
  searchInput: { flex: 1, minWidth: 0, height: 46, fontSize: 15 },
  chips: { gap: space.sm, paddingHorizontal: space.xl, paddingBottom: space.md },
  notice: { flexDirection: 'row', gap: space.md, padding: space.lg, borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth },
});
