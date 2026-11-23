import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import type { PortfolioPosition, Transaction, TransactionInput, TransactionKind, TransactionLog } from '@/api/client';
import { describeError } from '@/api/errors';
import { useAddTransaction, usePortfolio, usePrices, useTransactions, useUndoTransaction } from '@/api/hooks';
import { Field } from '@/components/Field';
import { Icon } from '@/components/Icon';
import { DisclaimerLine, FormScreen } from '@/components/Screen';
import { SearchSkeleton } from '@/components/Skeleton';
import { AppText, Card, IconButton, Notice, PrimaryButton, QueryNotice, Segmented } from '@/components/ui';
import {
  amount,
  calendarDay,
  codeOf,
  displayName,
  editable,
  marketOf,
  money,
  parseDay,
  parseDecimal,
  pct,
  quantity as quantityText,
  signedAmount,
  turkishToday,
  unitCost,
} from '@/lib/format';
import { directionColors, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const MAX_QUANTITY = 1e12;
const MAX_PRICE = 1e9;
const FIRST_SHOWN = 20;

const KIND_WORD: Record<TransactionKind, string> = { buy: 'Alış', sell: 'Satış', dividend: 'Temettü' };
const KINDS: { value: TransactionKind; label: string }[] = [
  { value: 'buy', label: 'Alış' },
  { value: 'sell', label: 'Satış' },
  { value: 'dividend', label: 'Temettü' },
];
const symbolOf = (currency: string) => (currency === 'TRY' ? '₺' : currency === 'USD' ? '$' : currency);

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function Figure({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <View style={styles.figure}>
      <AppText variant="caption" tone="muted">
        {label}
      </AppText>
      <AppText variant="callout" numeric color={color} style={{ fontWeight: '600' }}>
        {value}
      </AppText>
    </View>
  );
}

function Overview({ position, log, currency }: { position: PortfolioPosition | undefined; log: TransactionLog; currency: string }) {
  const t = useTheme();
  const [, pnlColor] = directionColors(t, signDirection(position?.pnl));
  return (
    <Card style={{ gap: space.md, padding: space.lg }}>
      {position ? (
        <View style={styles.between}>
          <View style={{ flexShrink: 1, gap: 2 }}>
            <AppText variant="title" numeric>
              {position.value === null ? 'Fiyat alınamadı' : amount(position.value, currency)}
            </AppText>
            <AppText variant="footnote" tone="muted" numeric>
              {`${quantityText(position.quantity)} adet · ort. ${unitCost(position.average_cost, currency)}`}
            </AppText>
          </View>
          {position.pnl === null ? null : (
            <View style={{ alignItems: 'flex-end', gap: 2 }}>
              <AppText variant="headline" numeric color={pnlColor}>
                {pct(position.pnl_ratio)}
              </AppText>
              <AppText variant="footnote" numeric color={pnlColor}>
                {signedAmount(position.pnl, currency)}
              </AppText>
            </View>
          )}
        </View>
      ) : (
        <AppText variant="footnote" tone="secondary">
          Bu varlıkta açık pozisyonunuz yok.
        </AppText>
      )}
      {(log.totals.length ? log.totals : [{ currency, realized_pnl: 0, dividends: 0 }]).map((total) => (
        <View key={total.currency} style={[styles.figures, { borderTopColor: t.border }]}>
          <Figure
            label="Gerçekleşen kâr/zarar"
            value={signedAmount(total.realized_pnl, total.currency)}
            color={directionColors(t, signDirection(total.realized_pnl))[1]}
          />
          <Figure label="Alınan temettü" value={amount(total.dividends, total.currency)} />
        </View>
      ))}
    </Card>
  );
}

function Entry({ entry, busy, onUndo }: { entry: Transaction; busy: boolean; onUndo: () => void }) {
  const t = useTheme();
  const [confirming, setConfirming] = useState(false);
  const { currency } = entry;
  const [, color] = directionColors(t, signDirection(entry.realized_pnl));
  const detail =
    entry.quantity !== null && entry.price !== null
      ? `${quantityText(entry.quantity)} adet × ${unitCost(entry.price, currency)}`
      : 'Alınan tutar';
  const label = `${KIND_WORD[entry.kind]}, ${calendarDay(entry.executed_on)}, ${detail}, ${amount(entry.amount, currency)}`;
  const gain = entry.realized_pnl === null ? null : `${signedAmount(entry.realized_pnl, currency)} · ${pct(entry.realized_pnl_ratio)}`;
  return (
    <View style={[styles.entry, entry.removable && { paddingBottom: 0 }, { borderBottomColor: t.border, opacity: busy ? 0.5 : 1 }]}>
      <View style={styles.between} accessible accessibilityLabel={gain ? `${label}, gerçekleşen kâr zarar ${gain}` : label}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <View style={styles.entryTitle}>
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              {KIND_WORD[entry.kind]}
            </AppText>
            <AppText variant="caption" tone="muted" numeric>
              {calendarDay(entry.executed_on)}
            </AppText>
          </View>
          <AppText variant="footnote" tone="muted" numeric>
            {detail}
          </AppText>
        </View>
        <View style={{ alignItems: 'flex-end', flexShrink: 1, gap: 2 }}>
          <AppText variant="callout" numeric>
            {amount(entry.amount, currency)}
          </AppText>
          {gain ? (
            <AppText variant="caption" numeric color={color} style={{ textAlign: 'right' }}>
              {gain}
            </AppText>
          ) : null}
        </View>
      </View>
      {entry.removable ? (
        <Pressable
          disabled={busy}
          onPress={() => (confirming ? onUndo() : setConfirming(true))}
          accessibilityRole="button"
          accessibilityLabel={confirming ? `Geri almayı onayla: ${label}` : `Geri al: ${label}`}
          style={({ pressed }) => [styles.undo, pressed && { opacity: 0.6 }]}>
          <AppText variant="footnote" color={confirming ? t.downText : t.textSecondary} style={{ fontWeight: '600' }}>
            {confirming ? 'Geri almak için tekrar dokunun' : 'Geri al'}
          </AppText>
        </Pressable>
      ) : null}
    </View>
  );
}

function AddForm({
  symbol,
  currency,
  held,
  last,
  kinds,
  onDone,
}: {
  symbol: string;
  currency: string;
  held: number;
  last: number | undefined;
  kinds: typeof KINDS;
  onDone: () => void;
}) {
  const t = useTheme();
  const today = turkishToday();
  const [kind, setKind] = useState<TransactionKind>(kinds[0]?.value ?? 'buy');
  const [quantity, setQuantity] = useState('');
  const [price, setPrice] = useState(last === undefined ? '' : editable(last));
  const [received, setReceived] = useState('');
  const [day, setDay] = useState(calendarDay(today));
  const adder = useAddTransaction();

  const q = parseDecimal(quantity);
  const p = parseDecimal(price);
  const a = parseDecimal(received);
  const date = parseDay(day);
  const dividend = kind === 'dividend';
  const tooMany = kind === 'sell' && q !== null && q > held + 1e-8;
  const numbers = dividend
    ? a !== null && a >= 0.01
    : q !== null && p !== null && q > 0 && p > 0 && q <= MAX_QUANTITY && p <= MAX_PRICE && !tooMany;
  const dateProblem = !date ? 'Tarihi gün.ay.yıl olarak girin, örneğin 24.11.2026.' : date > today ? 'Tarih gelecekte olamaz.' : null;
  const badNumber = (text: string, v: number | null) => !!text && (v === null || v <= 0);
  const problem = tooMany
    ? `En fazla ${quantityText(held)} adet satılabilir.`
    : (dividend ? badNumber(received, a) : badNumber(quantity, q) || badNumber(price, p))
      ? 'Sıfırdan büyük bir sayı girin, örneğin 12,5.'
      : dateProblem;

  const submit = () => {
    if (!numbers || !date || dateProblem) return;
    const body: TransactionInput = dividend
      ? { symbol, kind, amount: a, executed_on: date }
      : { symbol, kind, quantity: q, price: p, executed_on: date };
    adder.add(body, onDone);
  };

  return (
    <View style={{ gap: space.lg }}>
      <Segmented label="İşlem türü" options={kinds} value={kind} onChange={setKind} fill />
      {dividend ? (
        <Field label="Alınan toplam temettü" value={received} onChange={setReceived} placeholder="0,00" suffix={symbolOf(currency)} />
      ) : (
        <>
          <Field label="Adet" value={quantity} onChange={setQuantity} placeholder="0" suffix="adet" />
          <Field label="Fiyat (adet başına)" value={price} onChange={setPrice} placeholder="0,00" suffix={symbolOf(currency)} />
        </>
      )}
      <Field label="Tarih (gün.ay.yıl)" value={day} onChange={setDay} placeholder="24.11.2026" keyboard="numbers-and-punctuation" />
      <View style={{ minHeight: 18 }} accessibilityLiveRegion="polite">
        {problem ? (
          <AppText variant="footnote" color={t.warnText}>
            {problem}
          </AppText>
        ) : !dividend && numbers && q !== null && p !== null ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {`${quantityText(q)} × ${unitCost(p, currency)} = ${amount(q * p, currency)}`}
          </AppText>
        ) : null}
      </View>
      {adder.error ? <Notice {...describeError(adder.error)} /> : null}
      <PrimaryButton label={`${KIND_WORD[kind]} kaydet`} busy={adder.isPending} disabled={!numbers || !!dateProblem} onPress={submit} />
    </View>
  );
}

function Holding({ symbol, position, log }: { symbol: string; position: PortfolioPosition | undefined; log: TransactionLog }) {
  const t = useTheme();
  const [adding, setAdding] = useState(log.count === 0 && !position);
  const [all, setAll] = useState(false);
  const undo = useUndoTransaction();
  const market = marketOf(symbol);
  const prices = usePrices(symbol, '1mo');
  const currency = position?.currency ?? prices.data?.currency ?? (market === 'BIST' || market === 'TEFAS' ? 'TRY' : 'USD');
  const last = prices.data?.bars.at(-1)?.c;
  const kinds = KINDS.filter((k) => k.value === 'buy' || (k.value === 'sell' ? !!position : !!position || log.count > 0));
  const entries = all ? log.transactions : log.transactions.slice(0, FIRST_SHOWN);

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.body}>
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
      <Overview position={position} log={log} currency={currency} />
      <View style={styles.links}>
        <Pressable
          onPress={() => router.replace({ pathname: '/asset/[symbol]', params: { symbol } })}
          accessibilityRole="button"
          style={({ pressed }) => [styles.link, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
          <Icon name="chart" size={16} color={t.text} />
          <AppText variant="callout" style={{ fontWeight: '600' }}>
            Grafik ve analiz
          </AppText>
        </Pressable>
        {position ? (
          <Pressable
            onPress={() => router.replace({ pathname: '/position', params: { symbol } })}
            accessibilityRole="button"
            style={({ pressed }) => [styles.link, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              Düzenle
            </AppText>
          </Pressable>
        ) : null}
      </View>
      {adding ? (
        <View style={{ gap: space.md }}>
          <View style={styles.between}>
            <AppText variant="headline">İşlem ekle</AppText>
            <Pressable onPress={() => setAdding(false)} accessibilityRole="button" style={styles.textButton}>
              <AppText variant="callout" tone="secondary" style={{ fontWeight: '600' }}>
                Vazgeç
              </AppText>
            </Pressable>
          </View>
          <AddForm
            key={kinds.length}
            symbol={symbol}
            currency={currency}
            held={position?.quantity ?? 0}
            last={last}
            kinds={kinds}
            onDone={() => setAdding(false)}
          />
        </View>
      ) : (
        <PrimaryButton label="İşlem ekle" onPress={() => setAdding(true)} />
      )}
      <View>
        <AppText variant="headline" style={{ paddingBottom: space.xs }}>
          İşlem geçmişi
        </AppText>
        {undo.error ? <Notice {...describeError(undo.error)} /> : null}
        {entries.length ? (
          entries.map((e) => <Entry key={e.id} entry={e} busy={undo.isPending} onUndo={() => undo.undo(e.id)} />)
        ) : (
          <AppText variant="footnote" tone="secondary">
            Henüz kayıtlı işlem yok. Eklediğiniz alış, satış ve temettüler burada listelenir.
          </AppText>
        )}
        {!all && log.transactions.length > FIRST_SHOWN ? (
          <Pressable onPress={() => setAll(true)} accessibilityRole="button" style={styles.undo}>
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              Tümünü göster
            </AppText>
          </Pressable>
        ) : null}
      </View>
      <AppText variant="caption" tone="muted">
        Ortalama maliyet yöntemi kullanılır; komisyon ve vergi dahil değildir. Pozisyonu elle düzenlemek işlem olarak kaydedilmez.
      </AppText>
      <DisclaimerLine text={log.disclaimer} />
    </ScrollView>
  );
}

/** Position, realised profit/loss and transaction log of one asset. */
export default function HoldingScreen() {
  const t = useTheme();
  const { symbol: raw } = useLocalSearchParams<{ symbol?: string }>();
  const symbol = String(raw ?? '').toUpperCase();
  const portfolio = usePortfolio();
  const log = useTransactions(symbol);
  const position = portfolio.data?.positions.find((p) => p.symbol === symbol);
  return (
    <FormScreen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          İşlemler
        </AppText>
        <IconButton icon="close" label="Kapat" color={t.text} onPress={close} />
      </View>
      {portfolio.data && log.data ? (
        <Holding key={symbol} symbol={symbol} position={position} log={log.data} />
      ) : (
        <View style={{ padding: space.xl }}>
          {portfolio.error ? <QueryNotice query={portfolio} /> : log.error ? <QueryNotice query={log} /> : <SearchSkeleton />}
        </View>
      )}
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.sm, height: 56 },
  body: { paddingHorizontal: space.xl, paddingTop: space.sm, paddingBottom: space.xxxl, gap: space.xl },
  between: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.md },
  figures: { flexDirection: 'row', flexWrap: 'wrap', gap: space.md, borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space.md },
  figure: { flexGrow: 1, flexBasis: 120, gap: 2 },
  links: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  link: {
    flexGrow: 1,
    minHeight: 44,
    paddingHorizontal: space.lg,
    borderRadius: radius.lg,
    borderWidth: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
  },
  textButton: { height: 44, justifyContent: 'center' },
  entry: { borderBottomWidth: StyleSheet.hairlineWidth, paddingVertical: space.md },
  entryTitle: { flexDirection: 'row', alignItems: 'baseline', gap: space.sm },
  undo: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
});
