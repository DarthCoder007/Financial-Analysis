import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import type { PortfolioPosition } from '@/api/client';
import { describeError } from '@/api/errors';
import { useAssetSearch, usePortfolio, usePrices, usePutPosition, useRemovePosition, useWatchlist } from '@/api/hooks';
import { Field } from '@/components/Field';
import { Icon } from '@/components/Icon';
import { FormScreen } from '@/components/Screen';
import { SearchSkeleton } from '@/components/Skeleton';
import { AppText, CenterState, IconButton, Notice, PrimaryButton, QueryNotice } from '@/components/ui';
import { tx } from '@/i18n';
import { amount, codeOf, displayName, editable, marketOf, money, parseDecimal, quantity as quantityText, unitCost } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const MAX_QUANTITY = 1e12;
const MAX_COST = 1e9;

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function PositionForm({ symbol, position }: { symbol: string; position: PortfolioPosition | undefined }) {
  const t = useTheme();
  const market = marketOf(symbol);
  const prices = usePrices(symbol, '1mo');
  const currency = prices.data?.currency ?? position?.currency ?? (market === 'BIST' || market === 'TEFAS' ? 'TRY' : 'USD');
  const last = prices.data?.bars.at(-1)?.c;
  const [quantity, setQuantity] = useState(position ? editable(position.quantity) : '');
  const [cost, setCost] = useState(position ? editable(position.average_cost) : '');
  const [confirming, setConfirming] = useState(false);
  const put = usePutPosition();
  const remover = useRemovePosition();

  const q = parseDecimal(quantity);
  const c = parseDecimal(cost);
  const valid = q !== null && c !== null && q > 0 && c > 0 && q <= MAX_QUANTITY && c <= MAX_COST;
  const problem =
    (quantity && (q === null || q <= 0 || q > MAX_QUANTITY)) || (cost && (c === null || c <= 0 || c > MAX_COST))
      ? tx('Sıfırdan büyük bir sayı girin, örneğin 12,5.', 'Enter a number above zero, for example 12.5.')
      : null;
  const error = put.error ?? remover.error;
  const busy = put.isPending || remover.isPending;

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.form}>
      <View style={{ gap: 2 }}>
        <AppText variant="title">{codeOf(symbol)}</AppText>
        <AppText variant="footnote" tone="muted">
          {displayName(prices.data?.name ?? position?.name, market)}
        </AppText>
        {last !== undefined ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {tx('Son fiyat', 'Last price')} {money(last, currency, market)}
          </AppText>
        ) : null}
      </View>
      <Field label={tx('Adet', 'Quantity')} value={quantity} onChange={setQuantity} placeholder="0" suffix={tx('adet', 'units')} autoFocus={!position && Platform.OS !== 'web'} />
      <Field label={tx('Ortalama maliyet (adet başına)', 'Average cost (per unit)')} value={cost} onChange={setCost} placeholder={tx('0,00', '0.00')} suffix={currency === 'TRY' ? '₺' : currency === 'USD' ? '$' : currency} />
      <View style={{ minHeight: 18 }} accessibilityLiveRegion="polite">
        {problem ? (
          <AppText variant="footnote" color={t.warnText}>
            {problem}
          </AppText>
        ) : valid ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {quantityText(q)} × {unitCost(c, currency)} = {amount(q * c, currency)} {tx('toplam maliyet', 'total cost')}
          </AppText>
        ) : null}
      </View>
      {error ? <Notice {...describeError(error)} /> : null}
      <PrimaryButton
        label={position ? tx('Güncelle', 'Update') : tx('Portföye ekle', 'Add to portfolio')}
        busy={put.isPending}
        disabled={!valid || remover.isPending}
        onPress={() => valid && put.put(symbol, q, c, close)}
      />
      {position ? (
        <Pressable
          disabled={busy}
          onPress={() => (confirming ? remover.remove(symbol, close) : setConfirming(true))}
          accessibilityRole="button"
          accessibilityLabel={confirming ? tx('Silmeyi onayla', 'Confirm delete') : tx('Pozisyonu sil', 'Delete position')}
          style={({ pressed }) => [styles.remove, (pressed || busy) && { opacity: 0.6 }]}>
          <AppText variant="callout" color={t.downText} style={{ fontWeight: '600' }}>
            {remover.isPending ? tx('Siliniyor…', 'Deleting…') : confirming ? tx('Silmek için tekrar dokunun', 'Tap again to delete') : tx('Pozisyonu sil', 'Delete position')}
          </AppText>
        </Pressable>
      ) : null}
    </ScrollView>
  );
}

function AssetRow({ symbol, name, held, onPress }: { symbol: string; name: string | null; held: boolean; onPress: () => void }) {
  const t = useTheme();
  const code = codeOf(symbol);
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${code}, ${displayName(name, code)}${held ? tx(', portföyünüzde, düzenle', ', in your portfolio, edit') : tx(', portföye ekle', ', add to portfolio')}`}
      style={({ pressed }) => [styles.asset, { borderBottomColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
          <AppText variant="headline">{code}</AppText>
          <AppText variant="caption" tone="muted">
            {marketOf(symbol)}
          </AppText>
        </View>
        <AppText variant="footnote" tone="muted" numberOfLines={1}>
          {displayName(name, code)}
        </AppText>
      </View>
      {held ? (
        <AppText variant="caption" tone="muted">
          {tx('Portföyde', 'In portfolio')}
        </AppText>
      ) : (
        <Icon name="plus" size={18} strokeWidth={2.4} color={t.textSecondary} />
      )}
    </Pressable>
  );
}

function AssetPicker({ held, onPick }: { held: ReadonlySet<string>; onPick: (symbol: string) => void }) {
  const t = useTheme();
  const [query, setQuery] = useState('');
  const search = useAssetSearch(query);
  const watchlist = useWatchlist();
  const searching = query.trim().length > 0;
  const followed = (watchlist.data?.items ?? []).filter((i) => !held.has(i.symbol));
  const results = search.data?.items ?? [];
  return (
    <>
      <View style={{ paddingHorizontal: space.xl, paddingBottom: space.md }}>
        <View style={[styles.field, { backgroundColor: t.surface, borderColor: t.border }]}>
          <Icon name="search" size={18} color={t.textMuted} />
          <TextInput
            value={query}
            onChangeText={setQuery}
            placeholder={tx('Sembol veya şirket ara', 'Search symbol or company')}
            placeholderTextColor={t.textMuted}
            accessibilityLabel={tx('Sembol veya şirket adı ara', 'Search by symbol or company name')}
            autoCorrect={false}
            autoCapitalize="none"
            style={[styles.input, { color: t.text }]}
          />
          {search.isFetching && searching ? <ActivityIndicator size="small" color={t.textMuted} /> : null}
        </View>
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl }}>
        {searching ? (
          results.length ? (
            results.map((i) => <AssetRow key={i.symbol} symbol={i.symbol} name={i.name} held={held.has(i.symbol)} onPress={() => onPick(i.symbol)} />)
          ) : search.error ? (
            <QueryNotice query={search} />
          ) : search.data ? (
            <CenterState
              title={tx('Sonuç yok', 'No results')}
              message={tx('BIST kodu, TEFAS fon kodu veya şirket adı deneyin.', 'Try a BIST code, a TEFAS fund code or a company name.')}
            />
          ) : (
            <SearchSkeleton />
          )
        ) : followed.length ? (
          <>
            <AppText variant="caption" tone="muted" style={{ paddingTop: space.sm }}>
              {tx('Takip listenizden', 'From your watchlist')}
            </AppText>
            {followed.map((i) => (
              <AssetRow key={i.symbol} symbol={i.symbol} name={i.name} held={false} onPress={() => onPick(i.symbol)} />
            ))}
          </>
        ) : (
          <CenterState message={tx('Eklemek istediğiniz varlığı arayın.', 'Search for the asset you want to add.')} />
        )}
      </ScrollView>
    </>
  );
}

/** Adds a position (search, then amounts) or edits the one of `symbol`. */
export default function PositionScreen() {
  const t = useTheme();
  const { symbol: raw } = useLocalSearchParams<{ symbol?: string }>();
  const [picked, setPicked] = useState<string>();
  const symbol = picked ?? (raw ? String(raw).toUpperCase() : undefined);
  const portfolio = usePortfolio();
  const positions = portfolio.data?.positions ?? [];
  const position = positions.find((p) => p.symbol === symbol);

  return (
    <FormScreen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          {position ? tx('Pozisyonu düzenle', 'Edit position') : tx('Varlık ekle', 'Add asset')}
        </AppText>
        {picked ? (
          <Pressable onPress={() => setPicked(undefined)} accessibilityRole="button" style={styles.textButton}>
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              {tx('Değiştir', 'Change')}
            </AppText>
          </Pressable>
        ) : null}
        <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={close} />
      </View>
      {!portfolio.data ? (
        // Without the current amounts a save could silently replace them.
        <View style={{ padding: space.xl }}>{portfolio.error ? <QueryNotice query={portfolio} /> : <SearchSkeleton />}</View>
      ) : symbol ? (
        <PositionForm key={symbol} symbol={symbol} position={position} />
      ) : (
        <AssetPicker held={new Set(positions.map((p) => p.symbol))} onPick={setPicked} />
      )}
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.sm, height: 56 },
  textButton: { height: 44, paddingHorizontal: space.md, justifyContent: 'center' },
  form: { paddingHorizontal: space.xl, paddingTop: space.md, paddingBottom: space.xxxl, gap: space.xl },
  field: {
    height: 50,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    gap: space.sm,
  },
  input: { flex: 1, minWidth: 0, height: 50, fontSize: 16 },
  remove: { minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  asset: { flexDirection: 'row', alignItems: 'center', gap: space.lg, minHeight: 64, paddingVertical: space.md, borderBottomWidth: StyleSheet.hairlineWidth },
});
