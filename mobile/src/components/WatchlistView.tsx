import { router } from 'expo-router';
import { createContext, type ReactNode, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Animated,
  FlatList,
  type LayoutChangeEvent,
  Platform,
  Pressable,
  RefreshControl,
  type StyleProp,
  StyleSheet,
  TextInput,
  View,
  type ViewStyle,
} from 'react-native';
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler';

import type { AssetSearchItem, WatchlistEntry } from '@/api/client';
import { describeError } from '@/api/errors';
import { useAddToWatchlist, useAssetSearch, usePrices, useRemoveFromWatchlist, useWatchlist } from '@/api/hooks';
import { Sparkline } from '@/components/charts';
import { DaisyBouquet } from './Botanical';
import { BreakingBanner } from '@/components/BreakingBanner';
import { DigestCard } from '@/components/DigestCard';
import { SignalScorecard } from '@/components/Scorecard';
import { Icon } from '@/components/Icon';
import { DisclaimerLine } from '@/components/Screen';
import { SearchSkeleton, WatchlistSkeleton } from '@/components/Skeleton';
import { AppText, CenterState, Chip, IconButton, Notice, Pill, QueryNotice, StatusPill } from '@/components/ui';
import { tx } from '@/i18n';
import { codeOf, displayName, money, pct } from '@/lib/format';
import { watchlistNotice } from '@/lib/freshness';
import { useReducedMotion } from '@/lib/motion';
import { useRadarBannerHeight } from '@/lib/overlay';
import { applyOrder, move, saveWatchlistOrder, useWatchlistOrder } from '@/lib/watchlistOrder';
import { directionColors, signDirection, STATUS_WORD } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const ROW_RIGHT_WIDTH = 124; // fits the longest status, "Yükselen trend"

type MarketFilter = 'ALL' | 'BIST' | 'TEFAS' | 'GLOBAL';
const FILTERS = (): { value: MarketFilter; label: string }[] => [
  { value: 'ALL', label: tx('Tümü', 'All') },
  { value: 'BIST', label: 'BIST' },
  { value: 'TEFAS', label: 'TEFAS' },
  { value: 'GLOBAL', label: 'Global' },
];
type Sample = { symbol: string; name: string; kind: string };
const SAMPLES = (): readonly Sample[] => [
  { symbol: 'BIST:THYAO', name: 'Türk Hava Yolları', kind: tx('BIST hissesi', 'BIST stock') },
  { symbol: 'TEFAS:AFT', name: 'Ak Portföy Yeni Teknolojiler', kind: tx('TEFAS fonu', 'TEFAS fund') },
  { symbol: 'NASDAQ:AAPL', name: 'Apple', kind: tx('ABD hissesi', 'US stock') },
];

function inMarket(market: string, f: MarketFilter): boolean {
  if (f === 'ALL') return true;
  if (f === 'GLOBAL') return market === 'NASDAQ' || market === 'NYSE';
  return market === f;
}

function openAsset(symbol: string) {
  router.push({ pathname: '/asset/[symbol]', params: { symbol } });
}

type Step = (by: -1 | 1) => void;

function WatchRow({ entry, editing, onRemove, onStep }: { entry: WatchlistEntry; editing: boolean; onRemove: () => void; onStep?: Step }) {
  const t = useTheme();
  const prices = usePrices(entry.symbol, '1mo');
  const closes = useMemo(() => prices.data?.bars.map((b) => b.c) ?? [], [prices.data]);
  const q = entry.quote;
  const change = q?.change_1d ?? null;
  const [, changeColor] = directionColors(t, signDirection(change));
  const status = entry.technical_status;
  const code = codeOf(entry.symbol);
  const name = displayName(entry.name, code);

  return (
    <View style={[styles.row, { borderBottomColor: t.border }]}>
      {editing ? (
        <IconButton icon="minus" label={tx(`${code} takip listesinden çıkar`, `Remove ${code} from watchlist`)} color={t.downText} onPress={onRemove} />
      ) : null}
      <Pressable
        onPress={() => openAsset(entry.symbol)}
        // a hold starts a drag: it must not open the asset when the finger lifts
        onLongPress={onStep ? () => undefined : undefined}
        delayLongPress={HOLD_MS}
        disabled={editing}
        accessibilityActions={onStep ? SORT_ACTIONS() : undefined}
        onAccessibilityAction={onStep ? (e) => onStep(e.nativeEvent.actionName === 'moveUp' ? -1 : 1) : undefined}
        accessibilityRole="button"
        accessibilityLabel={`${code}, ${name}, ${money(q?.last_price, q?.currency ?? null, entry.market)}, ${tx('günlük', 'daily')} ${pct(change)}${status ? `, ${STATUS_WORD[status]}` : ''}${entry.new_kap ? tx(', yeni KAP bildirimi', ', new KAP disclosure') : ''}`}
        style={({ pressed }) => [styles.rowMain, pressed && { opacity: 0.6 }]}>
        <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <AppText variant="headline">{code}</AppText>
            {entry.new_kap ? <Pill label={tx('Yeni KAP', 'New KAP')} color={t.warnText} background={t.warnSoft} /> : null}
          </View>
          <AppText variant="footnote" tone="muted" numberOfLines={1}>
            {name}
          </AppText>
        </View>
        {!editing ? <Sparkline values={closes} /> : null}
        <View style={{ width: ROW_RIGHT_WIDTH, alignItems: 'flex-end', gap: 4 }}>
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
              {entry.quote_error === 'SYMBOL_NOT_FOUND' ? tx('Veri yok', 'No data') : tx('Fiyat alınamadı', 'No price')}
            </AppText>
          )}
          {status ? <StatusPill status={status} /> : null}
        </View>
      </Pressable>
    </View>
  );
}

const HOLD_MS = 320;
const SORT_ACTIONS = () => [
  { name: 'moveUp', label: tx('Yukarı taşı', 'Move up') },
  { name: 'moveDown', label: tx('Aşağı taşı', 'Move down') },
];

type Drag = { from: number; to: number; height: number };
const DragContext = createContext<Drag | null>(null);

/** How far a row steps aside while another one is dragged over it. */
function shiftOf(index: number, drag: Drag | null): number {
  if (!drag || index === drag.from) return 0;
  if (drag.from < drag.to && index > drag.from && index <= drag.to) return -drag.height;
  if (drag.to < drag.from && index >= drag.to && index < drag.from) return drag.height;
  return 0;
}

type CellProps = { index: number; style: StyleProp<ViewStyle> | undefined; children: ReactNode; onLayout?: (e: LayoutChangeEvent) => void };

/** List cell that lifts the dragged row above its neighbours (zIndex only works between sibling cells). */
function SortCell({ index, style, children, onLayout }: CellProps) {
  const drag = useContext(DragContext);
  return (
    <View style={[style, drag?.from === index && styles.lifted]} onLayout={onLayout}>
      {children}
    </View>
  );
}

/**
 * Press and hold a row, then drag it up or down. Before the hold ends the list scrolls as usual, so a quick swipe never
 * moves a row; once the row is lifted the list stops scrolling until it is dropped.
 */
function SortableRow({
  index,
  count,
  enabled,
  onLift,
  onOver,
  onDrop,
  children,
}: {
  index: number;
  count: number;
  enabled: boolean;
  onLift: (index: number, height: number) => void;
  onOver: (to: number) => void;
  onDrop: () => void;
  children: ReactNode;
}) {
  const t = useTheme();
  const reduced = useReducedMotion();
  const drag = useContext(DragContext);
  const height = useRef(76);
  const [dy] = useState(() => new Animated.Value(0));
  const [offset] = useState(() => new Animated.Value(0));
  const lifted = drag?.from === index;
  const shift = shiftOf(index, drag);
  const dragging = drag !== null;

  useEffect(() => {
    if (!dragging || reduced) offset.setValue(shift); // dropped: the new order takes the place at once
    else Animated.spring(offset, { toValue: shift, useNativeDriver: Platform.OS !== 'web', speed: 24, bounciness: 0 }).start();
  }, [shift, dragging, reduced, offset]);
  useEffect(() => {
    if (!lifted) dy.setValue(0);
  }, [lifted, dy]);

  const pan = usePanGesture({
    disableReanimated: true,
    enabled,
    maxPointers: 1,
    activateAfterLongPress: HOLD_MS,
    onActivate: () => {
      dy.setValue(0);
      onLift(index, height.current);
    },
    onUpdate: (e) => {
      dy.setValue(e.translationY);
      onOver(Math.max(0, Math.min(count - 1, index + Math.round(e.translationY / height.current))));
    },
    onDeactivate: onDrop,
  });

  return (
    <GestureDetector gesture={pan}>
      <Animated.View
        onLayout={(e) => {
          height.current = Math.max(44, e.nativeEvent.layout.height);
        }}
        style={
          lifted
            ? { backgroundColor: t.surface, borderRadius: radius.md, boxShadow: `0 8px 20px ${t.shadow}`, transform: [{ translateY: dy }, { scale: 1.02 }] }
            : { transform: [{ translateY: offset }] }
        }>
        {children}
      </Animated.View>
    </GestureDetector>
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
        accessibilityLabel={
          watched ? tx(`${item.code} takipte, çıkar`, `${item.code} on watchlist, remove`) : tx(`${item.code} takip listesine ekle`, `Add ${item.code} to watchlist`)
        }
        style={[
          styles.addButton,
          watched ? { borderColor: t.border } : { backgroundColor: t.accent, borderColor: t.accent },
        ]}>
        {busy ? (
          <ActivityIndicator size="small" color={watched ? t.text : t.onAccent} />
        ) : (
          <Icon name={watched ? 'check' : 'plus'} size={16} strokeWidth={2.6} color={watched ? t.text : t.onAccent} />
        )}
        <AppText variant="callout" color={watched ? t.text : t.onAccent} style={{ fontWeight: '600' }}>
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
            accessibilityLabel={`${s.name}, ${s.kind}, ${tx('takip listesine ekle', 'add to watchlist')}`}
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
            <View style={[styles.sampleAdd, { backgroundColor: t.accent }]}>
              {busy ? <ActivityIndicator size="small" color={t.onAccent} /> : <Icon name="plus" size={18} strokeWidth={2.6} color={t.onAccent} />}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

type Props = { query: string; setQuery: (q: string) => void; editing: boolean; setEditing: (on: boolean) => void };

/** Bottom padding of the list so that its last row scrolls clear of the floating summary button. */
export const FLOAT_CLEARANCE = 96;

export function WatchlistView({ query, setQuery, editing, setEditing }: Props) {
  const t = useTheme();
  const banner = useRadarBannerHeight();
  const [filter, setFilter] = useState<MarketFilter>('ALL');
  const [welcome, setWelcome] = useState(false); // keep offering samples after the first one is added
  const watchlist = useWatchlist();
  const search = useAssetSearch(query);
  const adder = useAddToWatchlist();
  const remover = useRemoveFromWatchlist();

  const saved = useWatchlistOrder();
  const items = useMemo(() => applyOrder(watchlist.data?.items ?? [], saved), [watchlist.data, saved]);
  const [drag, setDrag] = useState<Drag | null>(null);
  const watched = useMemo(() => new Set(items.map((i) => i.symbol)), [items]);
  const visible = items.filter((i) => inMarket(i.market, filter));
  const searching = query.trim().length > 0;
  const adding = adder.isPending ? adder.variables?.body.symbol : undefined;
  const busySymbol = adding ?? (remover.isPending ? remover.variables?.params.path.symbol : undefined);
  const mutationError = adder.error ?? remover.error;
  const quality = watchlist.error ? null : watchlistNotice(items);
  const otherSamples = SAMPLES().filter((s) => !watched.has(s.symbol));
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

  // Sorting a filtered part would be ambiguous: only the whole list is sorted.
  const sortable = filter === 'ALL' && !editing && items.length > 1;
  const reorder = (from: number, to: number) => {
    if (from !== to) saveWatchlistOrder(move(items, from, to).map((i) => i.symbol));
  };
  // The gesture callbacks read the latest drag from a ref: a drop may come before the next render.
  const dragRef = useRef<Drag | null>(null);
  const putDrag = (next: Drag | null) => {
    dragRef.current = next;
    setDrag(next);
  };
  const drop = () => {
    const d = dragRef.current;
    putDrag(null);
    if (d) reorder(d.from, d.to);
  };

  const toggle = (symbol: string) => (watched.has(symbol) ? remover.remove(symbol) : adder.add(symbol));

  return (
    <>
      <View style={{ paddingHorizontal: space.xl, gap: space.md, paddingBottom: space.md }}>
        <View style={[styles.search, { backgroundColor: t.surface, borderColor: t.border }]}>
          <Icon name="search" size={18} color={t.textMuted} />
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder={tx('Sembol veya şirket ara', 'Search symbol or company')}
            placeholderTextColor={t.textMuted}
            accessibilityLabel={tx('Sembol veya şirket adı ara', 'Search by symbol or company name')}
            autoCorrect={false}
            autoCapitalize="none"
            returnKeyType="search"
            style={[styles.searchInput, { color: t.text }]}
          />
          {searching ? <IconButton icon="close" size={16} label={tx('Aramayı temizle', 'Clear search')} onPress={() => setQuery('')} /> : null}
        </View>
        {!searching ? (
          <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            {FILTERS().map((f) => (
              <Chip key={f.value} label={f.label} selected={filter === f.value} onPress={() => setFilter(f.value)} />
            ))}
          </View>
        ) : null}
        {mutationError ? (
          <Notice {...describeError(mutationError)} />
        ) : null}
        {!searching && items.length && !editing ? <BreakingBanner /> : null}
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
              <CenterState
                title={tx('Sonuç yok', 'No results')}
                message={tx('BIST kodu, TEFAS fon kodu veya şirket adı deneyin.', 'Try a BIST code, a TEFAS fund code or a company name.')}
              />
            ) : undefined
          }
        />
      ) : (
        <DragContext.Provider value={drag}>
        <FlatList
          data={visible}
          keyExtractor={(i) => i.symbol}
          extraData={drag}
          scrollEnabled={!drag}
          CellRendererComponent={SortCell}
          ListHeaderComponent={items.length && !editing ? <DigestCard /> : undefined}
          // room for the floating summary button of the home screen
          contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: items.length ? FLOAT_CLEARANCE + banner : space.xxxl, flexGrow: 1 }}
          refreshControl={
            <RefreshControl refreshing={watchlist.isRefetching} onRefresh={() => void watchlist.refetch()} tintColor={t.accent} colors={[t.accent]} />
          }
          renderItem={({ item, index }) => (
            <SortableRow
              index={index}
              count={visible.length}
              enabled={sortable}
              onLift={(from, height) => putDrag({ from, to: from, height })}
              onOver={(to) => {
                const d = dragRef.current;
                if (d && d.to !== to) putDrag({ ...d, to });
              }}
              onDrop={drop}>
              <WatchRow
                entry={item}
                editing={editing}
                onRemove={() => remover.remove(item.symbol)}
                onStep={sortable ? (by) => reorder(index, Math.max(0, Math.min(items.length - 1, index + by))) : undefined}
              />
            </SortableRow>
          )}
          ListEmptyComponent={
            watchlist.isPending ? (
              <WatchlistSkeleton />
            ) : !watchlist.data ? undefined : items.length === 0 ? (
              <View style={{ paddingTop: space.lg, gap: space.lg }}>
                <DaisyBouquet align="flex-start" />
                <View style={{ gap: space.xs }}>
                  <AppText variant="title">{tx('Takip listenizi oluşturun', 'Build your watchlist')}</AppText>
                  <AppText variant="footnote" tone="secondary">
                    {tx('Yukarıdan arayın ya da bir örneğe dokunarak başlayın.', 'Search above or tap an example to start.')}
                  </AppText>
                </View>
                {samples}
              </View>
            ) : (
              <CenterState message={tx('Bu filtrede varlık yok.', 'No assets in this filter.')} />
            )
          }
          ListFooterComponent={
            items.length ? (
              <View style={{ marginTop: space.lg, gap: space.lg }}>
                {moreSamples ? (
                  <View style={{ gap: space.md }}>
                    <AppText variant="caption" tone="muted">
                      {tx('Diğer örnekler', 'More examples')}
                    </AppText>
                    {samples}
                  </View>
                ) : null}
                {!editing ? <SignalScorecard /> : null}
                <AppText variant="caption" tone="muted">
                  {tx(
                    `BIST 15 dk gecikmeli · ABD anlık · TEFAS günlük${sortable ? ' · Sıralamak için bir satıra basılı tutup sürükleyin' : ''}`,
                    `BIST 15 min delayed · US live · TEFAS daily${sortable ? ' · Press and hold a row, then drag to reorder' : ''}`,
                  )}
                </AppText>
              </View>
            ) : undefined
          }
        />
        </DragContext.Provider>
      )}
    </>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', borderBottomWidth: StyleSheet.hairlineWidth, minHeight: 76 },
  lifted: { zIndex: 10, elevation: 10 },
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
