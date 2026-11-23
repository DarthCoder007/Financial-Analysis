import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Platform, ScrollView, StyleSheet, View } from 'react-native';

import type { PriceAlert, PriceAlertKind } from '@/api/client';
import { describeError } from '@/api/errors';
import { useAddPriceAlert, usePriceAlerts, usePrices, useRemovePriceAlert } from '@/api/hooks';
import { useNotificationState } from '@/api/notifications';
import { Field } from '@/components/Field';
import { Icon } from '@/components/Icon';
import { DisclaimerLine, FormScreen } from '@/components/Screen';
import { SearchSkeleton } from '@/components/Skeleton';
import { AppText, IconButton, Notice, PrimaryButton, QueryNotice, Segmented } from '@/components/ui';
import { codeOf, displayName, marketOf, money, parseDecimal, relativeTime } from '@/lib/format';
import { supported as notificationsSupported } from '@/lib/notifications';
import { alertValue, conditionText, RSI_MAX, RSI_MIN } from '@/lib/priceAlerts';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

const MAX_PRICE = 1e9;

type Subject = 'price' | 'rsi';
type Side = 'above' | 'below';
const SUBJECTS: { value: Subject; label: string }[] = [
  { value: 'price', label: 'Fiyat' },
  { value: 'rsi', label: 'RSI' },
];
const SIDES: { value: Side; label: string }[] = [
  { value: 'above', label: 'Üstüne çıkınca' },
  { value: 'below', label: 'Altına inince' },
];

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function AlertRow({ alert, busy, onRemove }: { alert: PriceAlert; busy: boolean; onRemove: () => void }) {
  const t = useTheme();
  const done = alert.triggered_at !== null;
  const condition = conditionText(alert);
  return (
    <View style={[styles.row, { borderBottomColor: t.border, opacity: busy ? 0.5 : 1 }]}>
      <Icon name={done ? 'check' : 'bell'} size={18} color={done ? t.textSecondary : t.text} />
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" numeric style={{ fontWeight: '600' }}>
          {condition}
        </AppText>
        <AppText variant="caption" tone="muted" numeric>
          {done && alert.triggered_value !== null
            ? `Gerçekleşti: ${alertValue(alert, alert.triggered_value)} · ${relativeTime(alert.triggered_at ?? '')}`
            : `Bekliyor · ${relativeTime(alert.created_at)} kuruldu`}
        </AppText>
      </View>
      <IconButton icon="close" size={16} label={`Alarmı sil: ${condition}`} color={t.textSecondary} onPress={onRemove} />
    </View>
  );
}

function AlertForm({ symbol }: { symbol: string }) {
  const t = useTheme();
  const market = marketOf(symbol);
  const prices = usePrices(symbol, '1mo');
  const list = usePriceAlerts();
  const adder = useAddPriceAlert();
  const remover = useRemovePriceAlert();
  const notifications = useNotificationState().data;
  const [subject, setSubject] = useState<Subject>('price');
  const [side, setSide] = useState<Side>('above');
  const [text, setText] = useState('');

  const currency = prices.data?.currency ?? (market === 'BIST' || market === 'TEFAS' ? 'TRY' : 'USD');
  const last = prices.data?.bars.at(-1)?.c;
  const rsi = subject === 'rsi';
  const kind: PriceAlertKind = `${subject}_${side}`;
  const value = parseDecimal(text);
  const valid = value !== null && (rsi ? value >= RSI_MIN && value <= RSI_MAX : value > 0 && value <= MAX_PRICE);
  const problem = !text || valid ? null : rsi ? 'RSI eşiği 1 ile 99 arasında olmalı.' : 'Sıfırdan büyük bir fiyat girin, örneğin 12,5.';
  const silent = notificationsSupported && notifications && !(notifications.choice === true && notifications.permission === 'granted');
  const mine = (list.data?.items ?? []).filter((a) => a.symbol === symbol);
  const change = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    adder.reset(); // the message belonged to the previous condition
  };

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.form}>
      <View style={{ gap: 2 }}>
        <AppText variant="title">{codeOf(symbol)}</AppText>
        <AppText variant="footnote" tone="muted">
          {displayName(prices.data?.name, market)}
        </AppText>
        {last !== undefined ? (
          <AppText variant="footnote" tone="secondary" numeric>
            Son fiyat {money(last, currency, market)}
          </AppText>
        ) : null}
      </View>
      <View style={{ gap: space.md }}>
        <Segmented
          label="Alarm türü"
          options={SUBJECTS}
          value={subject}
          fill
          onChange={(v) => {
            change(setSubject)(v);
            setText('');
          }}
        />
        <Segmented label="Koşul" options={SIDES} value={side} onChange={change(setSide)} fill />
      </View>
      <Field
        label={rsi ? 'RSI eşiği (14 günlük)' : 'Alarm fiyatı'}
        value={text}
        onChange={change(setText)}
        placeholder={rsi ? (side === 'below' ? '30' : '70') : '0,00'}
        suffix={rsi ? undefined : currency === 'TRY' ? '₺' : currency === 'USD' ? '$' : currency}
        autoFocus={Platform.OS !== 'web'}
      />
      <View style={{ minHeight: 18 }} accessibilityLiveRegion="polite">
        {problem ? (
          <AppText variant="footnote" color={t.warnText}>
            {problem}
          </AppText>
        ) : valid ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {conditionText({ kind, currency, market: market as PriceAlert['market'], threshold: value })} olduğunda bir kez haber verilir.
          </AppText>
        ) : null}
      </View>
      {adder.error || remover.error ? <Notice {...describeError(adder.error ?? remover.error)} /> : null}
      <PrimaryButton
        label="Alarm Kur"
        busy={adder.isPending}
        disabled={!valid}
        onPress={() => valid && adder.add({ symbol, kind, threshold: value }, () => setText(''))}
      />
      {silent ? (
        <Notice title="Bildirimler kapalı" message="Alarm gerçekleştiğinde haber verilmesi için Ayarlar’dan bildirimleri açın." />
      ) : null}
      {mine.length ? (
        <View>
          <AppText variant="caption" tone="muted">
            Bu varlığın alarmları
          </AppText>
          {mine.map((a) => (
            <AlertRow key={a.id} alert={a} busy={remover.isPending && remover.variables?.params.path.alert_id === a.id} onRemove={() => remover.remove(a.id)} />
          ))}
        </View>
      ) : list.error ? (
        <QueryNotice query={list} />
      ) : null}
      <AppText variant="caption" tone="muted">
        Alarmlar yaklaşık 10 dakikada bir, gecikmeli olabilen son fiyatla sunucuda kontrol edilir; arada oluşup geri dönen hareketler
        kaçabilir. RSI, günlük mumlardan hesaplanır.
      </AppText>
      <DisclaimerLine text={list.data?.disclaimer} />
    </ScrollView>
  );
}

/** Sets a price or RSI alert for `symbol` and lists its alerts. */
export default function PriceAlertScreen() {
  const t = useTheme();
  const { symbol: raw } = useLocalSearchParams<{ symbol?: string }>();
  const symbol = raw ? String(raw).toUpperCase() : undefined;
  return (
    <FormScreen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          Alarm Kur
        </AppText>
        <IconButton icon="close" label="Kapat" color={t.text} onPress={close} />
      </View>
      {symbol ? (
        <AlertForm key={symbol} symbol={symbol} />
      ) : (
        <View style={{ padding: space.xl }}>
          <SearchSkeleton />
        </View>
      )}
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.sm, height: 56 },
  form: { paddingHorizontal: space.xl, paddingTop: space.md, paddingBottom: space.xxxl, gap: space.xl },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, borderBottomWidth: StyleSheet.hairlineWidth },
});
