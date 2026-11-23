import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, StyleSheet, TextInput, View } from 'react-native';

import type { AssetSearchItem, WatchlistEntry } from '@/api/client';
import { describeError } from '@/api/errors';
import { useAddToWatchlist, useAssetSearch, usePrices, useRemoveFromWatchlist, useWatchlist } from '@/api/hooks';
import { Sparkline } from '@/components/charts';
import { Icon } from '@/components/Icon';
import { DisclaimerLine, LargeHeader, Screen } from '@/components/Screen';
import { SearchSkeleton, WatchlistSkeleton } from '@/components/Skeleton';
import { AppText, CenterState, Chip, IconButton, Notice, Pill, QueryNotice } from '@/components/ui';
import { codeOf, displayName, money, pct } from '@/lib/format';
import { watchlistNotice } from '@/lib/freshness';
import { directionColors, SCENARIO_WORD, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

type MarketFilter = 'ALL' | 'BIST' | 'TEFAS' | 'GLOBAL';
const FILTERS: { value: MarketFilter; label: string }[] = [
  { value: 'ALL', label: 'Tümü' },
  { value: 'BIST', label: 'BIST' },
  { value: 'TEFAS', label: 'TEFAS' },
  { value: 'GLOBAL', label: 'Global' },
];
type Sample = { symbol: string; name: string; kind: string };
const SAMPLES: readonly Sample[] = [
  { symbol: 'BIST:THYAO', name: 'Türk Hava Yolları', kind: 'BIST hissesi' },
  { symbol: 'TEFAS:AFT', name: 'Ak Portföy Yeni Teknolojiler', kind: 'TEFAS fonu' },
  { symbol: 'NASDAQ:AAPL', name: 'Apple', kind: 'ABD hissesi' },
];

function inMarket(market: string, f: MarketFilter): boolean {
  if (f === 'ALL') return true;
  if (f === 'GLOBAL') return market === 'NASDAQ' || market === 'NYSE';
  return market === f;
}

function openAsset(symbol: string) {
  router.push({ pathname: '/asset/[symbol]', params: { symbol } });
}

function WatchRow({ entry, editing, onRemove }: { entry: WatchlistEntry; editing: boolean; onRemove: () => void }) {
  const t = useTheme();
  const prices = usePrices(entry.symbol, '1mo');
  const closes = useMemo(() => prices.data?.bars.map((b) => b.c) ?? [], [prices.data]);
  const q = entry.quote;
  const change = q?.change_1d ?? null;
  const [, changeColor] = directionColors(t, signDirection(change));
  const brief = entry.analysis;
  const badge = brief ? directionColors(t, brief.dominant_scenario === 'base' ? 'neutral' : brief.dominant_scenario) : null;
  const code = codeOf(entry.symbol);
  const name = displayName(entry.name, code);

  return (
    <View style={[styles.row, { borderBottomColor: t.border }]}>
      {editing ? (
        <IconButton icon="minus" label={`${code} takip listesinden çıkar`} color={t.downText} onPress={onRemove} />
      ) : null}
      <Pressable
        onPress={() => openAsset(entry.symbol)}
        disabled={editing}
        accessibilityRole="button"
        accessibilityLabel={`${code}, ${name}, ${money(q?.last_price, q?.currency ?? null, entry.market)}, günlük ${pct(change)}${brief ? `, ${SCENARIO_WORD[brief.dominant_scenario]}` : ''}${entry.new_kap ? ', yeni KAP bildirimi' : ''}`}
        style={({ pressed }) => [styles.rowMain, pressed && { opacity: 0.6 }]}>
        <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <AppText variant="headline">{code}</AppText>
            {entry.new_kap ? <Pill label="Yeni KAP" color={t.warnText} background={t.warnSoft} /> : null}
          </View>
          <AppText variant="footnote" tone="muted" numberOfLines={1}>
            {name}
          </AppText>
        </View>
        {!editing ? <Sparkline values={closes} /> : null}
        <View style={{ width: 112, alignItems: 'flex-end', gap: 4 }}>
          {q ? (
            <>
              <AppText variant="headline" numeric numberOfLines={1}>
                {money(q.last_price, q.currency, entry.market)}
              </AppText>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <AppText variant="footnote" numeric color={changeColor} style={{ fontWeight: '600' }}>
                  {pct(change)}
                </AppText>
              </View>
            </>
          ) : (
            <AppText variant="footnote" tone="muted">
              {entry.quote_error === 'SYMBOL_NOT_FOUND' ? 'Veri yok' : 'Fiyat alınamadı'}
            </AppText>
          )}
          {brief && badge ? (
            <Pill label={SCENARIO_WORD[brief.dominant_scenario]} color={badge[1]} background={badge[2]} />
          ) : null}
        </View>
      </Pressable>
    </View>
  );
}

function SearchRow({ item, watched, busy, onToggle }: { item: AssetSearchItem; watched: boolean; busy: boolean; onToggle: () => void }) {
  const t = useTheme();
  return (
    <View style={[styles.row, { borderBottomColor: t.border }]}>
      <Pressable
        onPress={() => openAsset(item.symbol)}
        accessibilityRole="button"
        style={({ pressed }) => [styles.rowMain, pressed && { opacity: 0.6 }]}>
        <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <AppText variant="headline">{item.code}</AppText>
            <AppText variant="caption" tone="muted">
              {item.market}
            </AppText>
          </View>
          <AppText variant="footnote" tone="muted" numberOfLines={1}>
            {displayName(item.name, item.code)}
          </AppText>
        </View>
      </Pressable>
      <Pressable
        onPress={onToggle}
        disabled={busy}
        accessibilityRole="button"
        accessibilityLabel={watched ? `${item.code} takipte, çıkar` : `${item.code} takip listesine ekle`}
        style={[
          styles.addButton,
          watched ? { borderColor: t.border } : { backgroundColor: t.text, borderColor: t.text },
        ]}>
        {busy ? (
          <ActivityIndicator size="small" color={watched ? t.text : t.inverse} />
        ) : (
          <Icon name={watched ? 'check' : 'plus'} size={16} strokeWidth={2.6} color={watched ? t.text : t.inverse} />
        )}
        <AppText variant="callout" color={watched ? t.text : t.inverse} style={{ fontWeight: '600' }}>
          {watched ? 'Takipte' : 'Ekle'}
        </AppText>
      </Pressable>
    </View>
  );
}

/** One-tap sample assets for a first launch or an empty list. */
function Samples({ samples, adding, onAdd }: { samples: readonly Sample[]; adding?: string; onAdd: (symbol: string) => void }) {
  const t = useTheme();
  const disabled = adding !== undefined;
  return (
    <View style={{ gap: space.md }}>
      {samples.map((s) => {
        const busy = adding === s.symbol;
        return (
          <Pressable
            key={s.symbol}
            onPress={() => onAdd(s.symbol)}
            disabled={disabled}
            accessibilityRole="button"
            accessibilityState={{ busy, disabled }}
            accessibilityLabel={`${s.name}, ${s.kind}, takip listesine ekle`}
            style={({ pressed }) => [styles.sample, { backgroundColor: t.surface, borderColor: t.border, opacity: pressed || (disabled && !busy) ? 0.6 : 1 }]}>
            <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <AppText variant="headline">{codeOf(s.symbol)}</AppText>
                <AppText variant="caption" tone="muted">
                  {s.kind}
                </AppText>
              </View>
              <AppText variant="footnote" tone="muted" numberOfLines={1}>
                {s.name}
              </AppText>
            </View>
            <View style={[styles.sampleAdd, { backgroundColor: t.text }]}>
              {busy ? <ActivityIndicator size="small" color={t.inverse} /> : <Icon name="plus" size={18} strokeWidth={2.6} color={t.inverse} />}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

export default function WatchlistScreen() {
  const t = useTheme();
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<MarketFilter>('ALL');
  const [editing, setEditing] = useState(false);
  const [welcome, setWelcome] = useState(false); // keep offering samples after the first one is added
  const watchlist = useWatchlist();
  const search = useAssetSearch(query);
  const adder = useAddToWatchlist();
  const remover = useRemoveFromWatchlist();

  const items = useMemo(() => watchlist.data?.items ?? [], [watchlist.data]);
  const watched = useMemo(() => new Set(items.map((i) => i.symbol)), [items]);
  const visible = items.filter((i) => inMarket(i.market, filter));
  const searching = query.trim().length > 0;
  const adding = adder.isPending ? adder.variables?.body.symbol : undefined;
  const busySymbol = adding ?? (remover.isPending ? remover.variables?.params.path.symbol : undefined);
  const mutationError = adder.error ?? remover.error;
  const quality = watchlist.error ? null : watchlistNotice(items);
  const otherSamples = SAMPLES.filter((s) => !watched.has(s.symbol));
  const samples = (
    <Samples
      samples={otherSamples}
      adding={adding}
      onAdd={(symbol) => {
        setWelcome(true);
        setEditing(false);
        adder.add(symbol);
      }}
    />
  );
  const moreSamples = welcome && !editing && otherSamples.length > 0;

  const toggle = (symbol: string) => (watched.has(symbol) ? remover.remove(symbol) : adder.add(symbol));

  return (
    <Screen>
      <LargeHeader
        title="Takip"
        subtitle={items.length ? `${items.length} varlık` : undefined}
        right={
          <>
            {items.length > 0 && !searching ? (
              <Pressable onPress={() => setEditing((v) => !v)} accessibilityRole="button" style={styles.textButton}>
                <AppText variant="callout" style={{ fontWeight: '600' }}>
                  {editing ? 'Bitti' : 'Düzenle'}
                </AppText>
              </Pressable>
            ) : null}
            <IconButton icon="settings" label="Ayarlar" onPress={() => router.push('/settings')} />
          </>
        }
      />

      <View style={{ paddingHorizontal: space.xl, gap: space.md, paddingBottom: space.md }}>
        <View style={[styles.search, { backgroundColor: t.surface, borderColor: t.border }]}>
          <Icon name="search" size={18} color={t.textMuted} />
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder="Sembol veya şirket ara"
            placeholderTextColor={t.textMuted}
            accessibilityLabel="Sembol veya şirket adı ara"
            autoCorrect={false}
            autoCapitalize="none"
            returnKeyType="search"
            style={[styles.searchInput, { color: t.text }]}
          />
          {searching ? <IconButton icon="close" size={16} label="Aramayı temizle" onPress={() => setQuery('')} /> : null}
        </View>
        {!searching ? (
          <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            {FILTERS.map((f) => (
              <Chip key={f.value} label={f.label} selected={filter === f.value} onPress={() => setFilter(f.value)} />
            ))}
          </View>
        ) : null}
        {mutationError ? (
          <Notice {...describeError(mutationError)} />
        ) : null}
        {!searching && items.length ? <DisclaimerLine text={watchlist.data?.disclaimer} /> : null}
        {!searching && watchlist.error ? <QueryNotice query={watchlist} /> : null}
        {!searching && quality ? <Notice {...quality} /> : null}
      </View>

      {searching ? (
        <FlatList
          data={search.data?.items ?? []}
          keyExtractor={(i) => i.symbol}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl }}
          renderItem={({ item }) => (
            <SearchRow item={item} watched={watched.has(item.symbol)} busy={busySymbol === item.symbol} onToggle={() => toggle(item.symbol)} />
          )}
          ListEmptyComponent={
            search.isFetching ? (
              <SearchSkeleton />
            ) : search.error ? (
              <QueryNotice query={search} />
            ) : search.data ? (
              <CenterState title="Sonuç yok" message="BIST kodu, TEFAS fon kodu veya şirket adı deneyin." />
            ) : undefined
          }
        />
      ) : (
        <FlatList
          data={visible}
          keyExtractor={(i) => i.symbol}
          contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl, flexGrow: 1 }}
          refreshControl={
            <RefreshControl refreshing={watchlist.isRefetching} onRefresh={() => void watchlist.refetch()} tintColor={t.textSecondary} />
          }
          renderItem={({ item }) => <WatchRow entry={item} editing={editing} onRemove={() => remover.remove(item.symbol)} />}
          ListEmptyComponent={
            watchlist.isPending ? (
              <WatchlistSkeleton />
            ) : !watchlist.data ? undefined : items.length === 0 ? (
              <View style={{ paddingTop: space.lg, gap: space.lg }}>
                <View style={{ gap: space.xs }}>
                  <AppText variant="title">Takip listenizi oluşturun</AppText>
                  <AppText variant="footnote" tone="secondary">
                    Yukarıdan arayın ya da bir örneğe dokunarak başlayın.
                  </AppText>
                </View>
                {samples}
              </View>
            ) : (
              <CenterState message="Bu filtrede varlık yok." />
            )
          }
          ListFooterComponent={
            items.length ? (
              <View style={{ marginTop: space.lg, gap: space.lg }}>
                {moreSamples ? (
                  <View style={{ gap: space.md }}>
                    <AppText variant="caption" tone="muted">
                      Diğer örnekler
                    </AppText>
                    {samples}
                  </View>
                ) : null}
                <AppText variant="caption" tone="muted">
                  Hisse fiyatları 15 dk gecikmeli; fonlarda günlük birim pay değeri gösterilir.
                </AppText>
              </View>
            ) : undefined
          }
        />
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', borderBottomWidth: StyleSheet.hairlineWidth, minHeight: 76 },
  rowMain: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.lg, paddingVertical: space.lg },
  search: {
    height: 46,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: space.md,
    gap: space.sm,
  },
  searchInput: { flex: 1, height: 46, fontSize: 15 },
  sample: { flexDirection: 'row', alignItems: 'center', gap: space.lg, padding: space.lg, borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth },
  sampleAdd: { width: 36, height: 36, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  textButton: { height: 44, paddingHorizontal: space.md, justifyContent: 'center' },
  addButton: {
    height: 36,
    minWidth: 96,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
  },
});
