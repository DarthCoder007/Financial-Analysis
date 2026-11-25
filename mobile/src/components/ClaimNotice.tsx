import { StyleSheet, View } from 'react-native';

import { type GuestClaim, setClaim, useSession } from '@/api/session';
import { codeOf } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, IconButton } from './ui';

function moved(claim: GuestClaim): string | null {
  const parts = [
    [claim.watchlist_added, 'takip'],
    [claim.positions_added, 'pozisyon'],
    [claim.transactions_added, 'işlem'],
    [claim.price_alerts_added, 'alarm'],
  ] as const;
  const text = parts.filter(([n]) => n > 0).map(([n, word]) => `${n} ${word}`);
  return text.length ? `${text.join(', ')} hesabınıza taşındı.` : null;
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
          Misafir verileriniz
        </AppText>
        {line ? (
          <AppText variant="footnote" tone="secondary" numeric>
            {line}
          </AppText>
        ) : null}
        {conflicts.length ? (
          <AppText variant="footnote" color={t.warnText}>
            {`${conflicts.slice(0, 5).join(', ')}${conflicts.length > 5 ? '…' : ''} hesabınızda farklı adet veya maliyetle kayıtlı. Hesaptaki kayıt korundu; misafir kaydı bu cihazda duruyor, çıkış yapınca görünür.`}
          </AppText>
        ) : null}
      </View>
      <IconButton icon="close" size={16} label="Bilgiyi kapat" onPress={() => setClaim(null)} />
    </View>
  );
}

const styles = StyleSheet.create({
  box: { flexDirection: 'row', gap: space.md, paddingLeft: space.lg, borderRadius: radius.lg },
  icon: { paddingTop: space.lg },
  text: { flex: 1, minWidth: 0, gap: 2, paddingVertical: space.md },
});
