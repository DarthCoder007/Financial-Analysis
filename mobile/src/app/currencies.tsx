import { useState } from 'react';
import { KeyboardAvoidingView, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import type { FxRateItem } from '@/api/client';
import { useFxRates } from '@/api/hooks';
import { TrendPill } from '@/components/DirectoryRow';
import { Field } from '@/components/Field';
import { rateValue, ratesOrigin } from '@/components/LiveRates';
import { BackHeader, DisclaimerLine, Screen } from '@/components/Screen';
import { DirectorySkeleton } from '@/components/Skeleton';
import { AppText, Card, Chip, IconButton, QueryNotice } from '@/components/ui';
import { tx } from '@/i18n';
import { convert, type Unit, unitPrices, UNITS } from '@/lib/convert';
import { nf, parseDecimal, pct } from '@/lib/format';
import { directionColors, signDirection, TREND_NOTE } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

const UNIT_OF: Partial<Record<FxRateItem['code'], Unit>> = {
  USDTRY: 'USD',
  EURTRY: 'EUR',
  GBPTRY: 'GBP',
  CHFTRY: 'CHF',
  GRAMTRY: 'GOLD',
  SILVERTRY: 'SILVER',
};
const unitLabel = (unit: Unit) => UNITS.find((u) => u.value === unit)?.label ?? unit;

function UnitChips({ label, value, available, onChange }: { label: string; value: Unit; available: readonly Unit[]; onChange: (u: Unit) => void }) {
  return (
    <View style={{ gap: space.sm }} accessibilityLabel={label}>
      <AppText variant="footnote" tone="secondary">
        {label}
      </AppText>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        {UNITS.filter((u) => available.includes(u.value)).map((u) => (
          <Chip key={u.value} label={u.label} selected={value === u.value} onPress={() => onChange(u.value)} />
        ))}
      </View>
    </View>
  );
}

function RateRow({ rate, onPress }: { rate: FxRateItem; onPress: (() => void) | undefined }) {
  const t = useTheme();
  const [, color] = directionColors(t, signDirection(rate.change_1d));
  return (
    <Pressable
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole={onPress ? 'button' : 'text'}
      accessibilityLabel={`${rate.label}, ${rate.name}, ${rateValue(rate)}, ${tx('günlük', 'daily')} ${pct(rate.change_1d)}. ${rate.summary}${onPress ? tx(' Çeviricide seç', ' Choose in converter') : ''}`}
      style={({ pressed }) => [styles.rate, { borderBottomColor: t.border }, pressed && { opacity: 0.6 }]}>
      <View style={styles.rateTop}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <AppText variant="headline">{rate.label}</AppText>
          <AppText variant="footnote" tone="muted" numberOfLines={1}>
            {rate.name}
          </AppText>
        </View>
        <View style={{ alignItems: 'flex-end', gap: 2 }}>
          <AppText variant="headline" numeric>
            {rateValue(rate)}
          </AppText>
          <AppText variant="footnote" numeric color={color} style={{ fontWeight: '600' }}>
            {pct(rate.change_1d)}
          </AppText>
        </View>
      </View>
      {rate.trend ? (
        <View style={{ flexDirection: 'row' }}>
          <TrendPill trend={rate.trend} />
        </View>
      ) : null}
      <AppText variant="footnote" tone="secondary">
        {rate.summary}
      </AppText>
    </Pressable>
  );
}

export default function CurrenciesScreen() {
  const t = useTheme();
  const rates = useFxRates();
  const [text, setText] = useState('100');
  const [from, setFrom] = useState<Unit>('USD');
  const [to, setTo] = useState<Unit>('TRY');

  const data = rates.data;
  const prices = unitPrices(data?.items ?? []);
  const available = UNITS.map((u) => u.value).filter((u) => prices[u] !== undefined);
  const typed = parseDecimal(text);
  const result = typed === null ? null : convert(typed, from, to, prices);
  const one = convert(1, from, to, prices);
  const swap = () => {
    setFrom(to);
    setTo(from);
  };
  const chooseFrom = (unit: Unit) => (unit === to ? swap() : setFrom(unit));
  const chooseTo = (unit: Unit) => (unit === from ? swap() : setTo(unit));

  return (
    <Screen>
      <BackHeader title={tx('Döviz', 'FX')} subtitle={data ? ratesOrigin(data) : undefined} />
      <KeyboardAvoidingView behavior="padding" style={{ flex: 1 }}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl, gap: space.lg }}
          refreshControl={<RefreshControl refreshing={rates.isRefetching} onRefresh={() => void rates.refetch()} tintColor={t.accent} colors={[t.accent]} />}>
          <DisclaimerLine text={data?.disclaimer} />
          {rates.error ? <QueryNotice query={rates} /> : null}
          {rates.isPending ? <DirectorySkeleton /> : null}
          {data && available.length > 1 ? (
            <Card style={{ gap: space.lg }}>
              <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                <AppText variant="headline" accessibilityRole="header" style={{ flex: 1 }}>
                  {tx('Kur çevirici', 'Currency converter')}
                </AppText>
                <IconButton icon="exchange" label={tx('Birimleri değiştir', 'Swap units')} onPress={swap} />
              </View>
              <Field label={tx('Tutar', 'Amount')} value={text} onChange={setText} placeholder="100" suffix={unitLabel(from)} />
              <UnitChips label={tx('Çevrilecek', 'From')} value={from} available={available} onChange={chooseFrom} />
              <UnitChips label={tx('Karşılığı', 'To')} value={to} available={available} onChange={chooseTo} />
              <View accessible accessibilityLiveRegion="polite" style={[styles.result, { borderTopColor: t.border }]}>
                <AppText variant="title" numeric>
                  {result === null ? '—' : `${nf(result, result >= 1 || result === 0 ? 2 : 4)} ${unitLabel(to)}`}
                </AppText>
                <AppText variant="caption" tone="muted" numeric>
                  {text.trim() && typed === null
                    ? tx('Geçerli bir tutar yazın, örneğin 1.250,50', 'Enter a valid amount, for example 1,250.50')
                    : one === null
                      ? tx('Bu birimin kuru şu anda alınamıyor.', 'No rate for this unit right now.')
                      : `1 ${unitLabel(from)} = ${nf(one, one >= 1 ? 4 : 6)} ${unitLabel(to)}`}
                </AppText>
              </View>
            </Card>
          ) : null}
          {data ? (
            <View>
              {data.items.map((rate) => {
                const unit = UNIT_OF[rate.code];
                return <RateRow key={rate.code} rate={rate} onPress={unit ? () => chooseFrom(unit) : undefined} />;
              })}
            </View>
          ) : null}
          {data?.unavailable.length ? (
            <AppText variant="footnote" tone="secondary">
              {tx('Bazı kurlar şu anda alınamıyor; birkaç dakika sonra yeniden denenir.', 'Some rates are unavailable right now; they are tried again in a few minutes.')}
            </AppText>
          ) : null}
          {data ? (
            <AppText variant="caption" tone="muted">
              {TREND_NOTE()} {data.note}
            </AppText>
          ) : null}
        </ScrollView>
      </KeyboardAvoidingView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  result: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space.lg, gap: space.xs },
  rate: { paddingVertical: space.lg, gap: space.sm, borderBottomWidth: StyleSheet.hairlineWidth },
  rateTop: { flexDirection: 'row', alignItems: 'flex-start', gap: space.md },
});
