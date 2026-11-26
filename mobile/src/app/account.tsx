import { router } from 'expo-router';
import { ScrollView, StyleSheet, View } from 'react-native';

import { useSignOut } from '@/api/auth';
import { type UserProfile, useSession } from '@/api/session';
import { AuthPortal } from '@/components/AuthPortal';
import { ClaimNotice } from '@/components/ClaimNotice';
import { Icon } from '@/components/Icon';
import { Screen } from '@/components/Screen';
import { AppText, Card, IconButton, SecondaryButton } from '@/components/ui';
import { tx } from '@/i18n';
import { calendarDay } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function Profile({ user }: { user: UserProfile }) {
  const t = useTheme();
  const signOut = useSignOut();
  return (
    <Screen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          {tx('Hesap', 'Account')}
        </AppText>
        <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={close} />
      </View>
      <ScrollView contentContainerStyle={styles.body}>
        <ClaimNotice />
        <Card style={styles.card}>
          <View style={[styles.avatar, { backgroundColor: t.surfaceAlt }]}>
            <Icon name="user" size={24} color={t.text} />
          </View>
          <View style={styles.who}>
            {user.full_name ? <AppText variant="headline">{user.full_name}</AppText> : null}
            <AppText variant={user.full_name ? 'footnote' : 'headline'} tone={user.full_name ? 'secondary' : 'primary'}>
              {user.email}
            </AppText>
            <AppText variant="caption" tone="muted" numeric>
              {tx(`${calendarDay(user.created_at.slice(0, 10))} tarihinden beri üye`, `Member since ${calendarDay(user.created_at.slice(0, 10))}`)}
            </AppText>
          </View>
        </Card>
        <AppText variant="footnote" tone="secondary">
          {tx(
            'Takip listeniz, portföyünüz, işlemleriniz ve alarmlarınız hesabınızda saklanır. Çıkış yapınca bu cihazda görünmez; yeniden giriş yaptığınızda geri gelir.',
            'Your watchlist, portfolio, transactions and alerts are kept in your account. After you sign out they are not shown on this device; they come back when you sign in again.',
          )}
        </AppText>
        <SecondaryButton label={signOut.isPending ? tx('Çıkılıyor…', 'Signing out…') : tx('Çıkış Yap', 'Sign Out')} disabled={signOut.isPending} onPress={() => signOut.mutate()} />
      </ScrollView>
    </Screen>
  );
}

export default function AccountScreen() {
  const { user } = useSession();
  return user ? <Profile user={user} /> : <AuthPortal onClose={close} />;
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.xs, height: 56 },
  body: { paddingHorizontal: space.xl, paddingTop: space.md, paddingBottom: space.xxxl, gap: space.xl },
  card: { flexDirection: 'row', alignItems: 'center', gap: space.lg },
  avatar: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
  who: { flex: 1, minWidth: 0, gap: 2 },
});
