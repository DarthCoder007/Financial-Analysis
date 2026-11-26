import { router } from 'expo-router';
import { memo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { DirectoryItem, Trend } from '@/api/client';
import { localized, tx } from '@/i18n';
import { displayName, money, pct } from '@/lib/format';
import { directionColors, DIRECTORY_TREND_WORD, signDirection, trendStyle } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { Badge, AppText } from './ui';

export function TrendPill({ trend }: { trend: Trend }) {
  const { icon, text, background } = trendStyle(useTheme(), trend);
  return (
    <View style={[styles.pill, { backgroundColor: background }]}>
      <Icon name={icon} size={12} strokeWidth={2.6} color={text} />
      <AppText variant="caption" color={text} style={{ fontWeight: '600' }}>
        {DIRECTORY_TREND_WORD[trend]}
      </AppText>
    </View>
  );
}

const STATE_TEXT = localized({
  tr: { ready: '', pending: 'Yükleniyor…', unavailable: 'Fiyat alınamadı' },
  en: { ready: '', pending: 'Loading…', unavailable: 'No price' },
});

export const DirectoryRow = memo(function DirectoryRow({ item }: { item: DirectoryItem }) {
  const t = useTheme();
  const [, changeColor] = directionColors(t, signDirection(item.change_1d));
  const name = displayName(item.name, item.code);
  const price = item.price === null ? STATE_TEXT[item.state] : money(item.price, item.currency, item.market);
  const spoken = [
    item.code,
    name,
    price,
    item.change_1d === null ? null : `${tx('günlük', 'daily')} ${pct(item.change_1d)}`,
    item.leverage ? `${tx('yüksek risk', 'high risk')}, ${item.leverage.label}` : null,
    item.trend ? DIRECTORY_TREND_WORD[item.trend] : null,
    item.summary,
  ];
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/asset/[symbol]', params: { symbol: item.symbol } })}
      disabled={!item.detail_available}
      accessibilityRole="button"
      accessibilityLabel={spoken.filter(Boolean).join(', ')}
      style={({ pressed }) => [styles.row, { borderBottomColor: t.border }, pressed && { opacity: 0.6 }]}>
      <View style={styles.top}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <View style={styles.line}>
            <AppText variant="headline">{item.code}</AppText>
            <AppText variant="caption" tone="muted">
              {item.market}
            </AppText>
          </View>
          <AppText variant="footnote" tone="muted" numberOfLines={1}>
            {name}
          </AppText>
        </View>
        <View style={{ alignItems: 'flex-end', gap: 2 }}>
          <AppText variant={item.price === null ? 'footnote' : 'headline'} tone={item.price === null ? 'muted' : 'primary'} numeric numberOfLines={1}>
            {price}
          </AppText>
          {item.change_1d !== null ? (
            <AppText variant="footnote" numeric color={changeColor} style={{ fontWeight: '600' }}>
              {pct(item.change_1d)}
            </AppText>
          ) : null}
        </View>
      </View>
      {item.trend || item.leverage ? (
        <View style={styles.pills}>
          {item.trend ? <TrendPill trend={item.trend} /> : null}
          {item.leverage ? (
            <>
              <Badge icon="bolt" label={item.leverage.label} color={t.text} background={t.surfaceAlt} />
              <Badge icon="alert" label={tx('Yüksek risk', 'High risk')} color={t.warnText} background={t.warnSoft} />
            </>
          ) : null}
        </View>
      ) : null}
      <AppText variant="footnote" tone="secondary">
        {item.summary}
      </AppText>
      {item.leverage ? (
        <AppText variant="caption" tone="muted">
          {item.leverage.description}
        </AppText>
      ) : null}
    </Pressable>
  );
});

const styles = StyleSheet.create({
  row: { paddingVertical: space.lg, gap: space.sm, borderBottomWidth: StyleSheet.hairlineWidth },
  top: { flexDirection: 'row', alignItems: 'flex-start', gap: space.md },
  line: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  pills: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill },
});
