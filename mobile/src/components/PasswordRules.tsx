import { StyleSheet, View } from 'react-native';

import { tx } from '@/i18n';
import type { PasswordCheck } from '@/lib/password';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText } from './ui';

/** Live list of the password rules. A met rule has a filled green tick, an open one a plain ring. */
export function PasswordRules({ checks }: { checks: PasswordCheck[] }) {
  const t = useTheme();
  return (
    <View style={styles.list} accessibilityLabel={tx('Şifre kuralları', 'Password rules')}>
      {checks.map(({ rule, label, met }) => (
        <View
          key={rule}
          accessible
          accessibilityLabel={`${label}: ${met ? tx('tamam', 'met') : tx('eksik', 'missing')}`}
          accessibilityLiveRegion="polite"
          style={styles.item}>
          <View
            style={[styles.mark, met ? { backgroundColor: t.success, borderColor: t.success } : { borderColor: t.neutral }]}>
            {met ? <Icon name="check" size={12} strokeWidth={3.4} color={t.onSuccess} /> : null}
          </View>
          <AppText variant="footnote" tone={met ? 'primary' : 'secondary'} style={styles.label}>
            {label}
          </AppText>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  list: { flexDirection: 'row', flexWrap: 'wrap', rowGap: space.sm },
  item: { width: '50%', flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingRight: space.sm },
  mark: { width: 18, height: 18, borderRadius: 9, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  label: { flex: 1, minWidth: 0 },
});
