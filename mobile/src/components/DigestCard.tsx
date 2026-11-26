import { router } from 'expo-router';
import { Pressable, StyleSheet, View } from 'react-native';

import { useDigest } from '@/api/hooks';
import { tx } from '@/i18n';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText } from './ui';

const DAY_MS = 24 * 60 * 60_000;

/** Entry to this morning's digest on the watchlist; gone after a day. */
export function DigestCard() {
  const t = useTheme();
  const query = useDigest();
  const digest = query.data?.digest;
  if (!digest || query.dataUpdatedAt - Date.parse(digest.generated_at) > DAY_MS) return null;
  return (
    <Pressable
      onPress={() => router.push('/digest')}
      accessibilityRole="button"
      accessibilityLabel={`${tx('Sabah bülteni', 'Morning brief')}. ${digest.bullets[0] ?? ''}`}
      style={({ pressed }) => [styles.card, { backgroundColor: t.surface, borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <Icon name="news" size={18} color={t.textSecondary} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {tx('Sabah bülteni', 'Morning brief')}
        </AppText>
        <AppText variant="caption" tone="secondary" numberOfLines={1}>
          {digest.bullets[0]}
        </AppText>
      </View>
      <View style={{ transform: [{ rotate: '-90deg' }] }}>
        <Icon name="chevronDown" size={18} color={t.textMuted} />
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    minHeight: 60,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
