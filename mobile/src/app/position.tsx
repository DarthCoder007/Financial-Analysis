import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import type { PortfolioPosition } from '@/api/client';
import { describeError } from '@/api/errors';
import { useAssetSearch, usePortfolio, usePrices, usePutPosition, useRemovePosition, useWatchlist } from '@/api/hooks';
import { Icon } from '@/components/Icon';
import { FormScreen } from '@/components/Screen';
import { SearchSkeleton } from '@/components/Skeleton';
import { AppText, CenterState, IconButton, Notice, PrimaryButton, QueryNotice } from '@/components/ui';
import { amount, codeOf, displayName, editable, marketOf, money, parseDecimal, quantity as quantityText, unitCost } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const MAX_QUANTITY = 1e12;
const MAX_COST = 1e9;

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function Field({ label, value, onChange, placeholder, suffix, autoFocus }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  suffix: string;
  autoFocus?: boolean;
}) {
  const t = useTheme();
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="footnote" tone="secondary">
        {label}
      </AppText>
      <View style={[styles.field, { backgroundColor: t.surface, borderColor: t.border }]}>
        <TextInput
          value={value}
          onChangeText={onChange}
          placeholder={placeholder}
          placeholderTextColor={t.textMuted}
          accessibilityLabel={label}
          keyboardType="decimal-pad"
          inputMode="decimal"
          autoCorrect={false}
          autoFocus={autoFocus}
          maxLength={24}
          style={[styles.input, { color: t.text }]}
        />
        <AppText variant="callout" tone="muted">
          {suffix}
        </AppText>
      </View>
    </View>
  );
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
      ? 'Sıfırdan büyük bir sayı girin, örneğin 12,5.'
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
            Son fiyat {money(last, currency, market)}
          </AppText>
        ) : null}
      </View>
      <Field label="Adet" value={quantity} onChange={setQuantity} placeholder="0" suffix="adet" autoFocus={!position && Platform.OS !== 'web'} />
      <Field label="Ortalama maliyet (adet başına)" value={cost} onChange={setCost} placeholder="0,00" suffix={currency === 'TRY' ? '₺' : currency === 'USD' ? '$' : currency} />
      <View style={{ minHeight: 18 }} accessibilityLiveRegion="polite">
        {problem ? (
          <AppText variant="footnote" color={t.warnText}>
            {problem}
          </AppText>
        ) : valid ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {quantityText(q)} × {unitCost(c, currency)} = {amount(q * c, currency)} toplam maliyet
          </AppText>
        ) : null}
      </View>
      {error ? <Notice {...describeError(error)} /> : null}
      <PrimaryButton
        label={position ? 'Güncelle' : 'Portföye ekle'}
        busy={put.isPending}
        disabled={!valid || remover.isPending}
        onPress={() => valid && put.put(symbol, q, c, close)}
      />
      {position ? (
        <Pressable
          disabled={busy}
          onPress={() => (confirming ? remover.remove(symbol, close) : setConfirming(true))}
          accessibilityRole="button"
          accessibilityLabel={confirming ? 'Silmeyi onayla' : 'Pozisyonu sil'}
          style={({ pressed }) => [styles.remove, (pressed || busy) && { opacity: 0.6 }]}>
          <AppText variant="callout" color={t.downText} style={{ fontWeight: '600' }}>
            {remover.isPending ? 'Siliniyor…' : confirming ? 'Silmek için tekrar dokunun' : 'Pozisyonu sil'}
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
      accessibilityLabel={`${code}, ${displayName(name, code)}${held ? ', portföyünüzde, düzenle' : ', portföye ekle'}`}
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
          Portföyde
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
            placeholder="Sembol veya şirket ara"
            placeholderTextColor={t.textMuted}
            accessibilityLabel="Sembol veya şirket adı ara"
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
            <CenterState title="Sonuç yok" message="BIST kodu, TEFAS fon kodu veya şirket adı deneyin." />
          ) : (
            <SearchSkeleton />
          )
        ) : followed.length ? (
          <>
            <AppText variant="caption" tone="muted" style={{ paddingTop: space.sm }}>
              Takip listenizden
            </AppText>
            {followed.map((i) => (
              <AssetRow key={i.symbol} symbol={i.symbol} name={i.name} held={false} onPress={() => onPick(i.symbol)} />
            ))}
          </>
        ) : (
          <CenterState message="Eklemek istediğiniz varlığı arayın." />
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
          {position ? 'Pozisyonu düzenle' : 'Varlık ekle'}
        </AppText>
        {picked ? (
          <Pressable onPress={() => setPicked(undefined)} accessibilityRole="button" style={styles.textButton}>
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              Değiştir
            </AppText>
          </Pressable>
        ) : null}
        <IconButton icon="close" label="Kapat" color={t.text} onPress={close} />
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
