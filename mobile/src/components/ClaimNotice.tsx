import { StyleSheet, View } from 'react-native';

import { type GuestClaim, setClaim, useSession } from '@/api/session';
import { tx } from '@/i18n';
import { codeOf } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, IconButton } from './ui';

function moved(claim: GuestClaim): string | null {
  const parts = [
    [claim.watchlist_added, tx('takip', 'watchlist'), tx('takip', 'watchlist')],
    [claim.positions_added, tx('pozisyon', 'position'), tx('pozisyon', 'positions')],
    [claim.transactions_added, tx('işlem', 'transaction'), tx('işlem', 'transactions')],
    [claim.price_alerts_added, tx('alarm', 'alert'), tx('alarm', 'alerts')],
  ] as const;
  const text = parts.filter(([n]) => n > 0).map(([n, one, many]) => `${n} ${n === 1 ? one : many}`);
  return text.length ? tx(`${text.join(', ')} hesabınıza taşındı.`, `${text.join(', ')} moved to your account.`) : null;
}

/** Tells once, after signing in, what happened to the guest's lists. */
export function ClaimNotice() {
  const t = useTheme();
  const { claim, user } = useSession();
  if (!claim || !user) return null;
  const line = moved(claim);
  const conflicts = claim.positions_conflicting.map(codeOf);
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={[styles.box, { backgroundColor: t.surfaceAlt }]}>
      <View style={styles.icon}>
        <Icon name="check" size={18} strokeWidth={2.4} color={t.success} />
      </View>
      <View style={styles.text}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {tx('Misafir verileriniz', 'Your guest data')}
        </AppText>
        {line ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {line}
          </AppText>
        ) : null}
        {conflicts.length ? (
          <AppText variant="footnote" color={t.warnText}>
            {`${conflicts.slice(0, 5).join(', ')}${conflicts.length > 5 ? '…' : ''} ${tx(
              'hesabınızda farklı adet veya maliyetle kayıtlı. Hesaptaki kayıt korundu; misafir kaydı bu cihazda duruyor, çıkış yapınca görünür.',
              'is saved in your account with a different quantity or cost. The account record was kept; the guest record stays on this device and shows when you sign out.',
            )}`}
          </AppText>
        ) : null}
      </View>
      <IconButton icon="close" size={16} label={tx('Bilgiyi kapat', 'Dismiss')} onPress={() => setClaim(null)} />
    </View>
  );
}

const styles = StyleSheet.create({
  box: { flexDirection: 'row', gap: space.md, paddingLeft: space.lg, borderRadius: radius.lg },
  icon: { paddingTop: space.lg },
  text: { flex: 1, minWidth: 0, gap: 2, paddingVertical: space.md },
});
