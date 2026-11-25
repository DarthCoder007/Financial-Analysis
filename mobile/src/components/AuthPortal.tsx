import { Image } from 'expo-image';
import { useState } from 'react';
import { Keyboard, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useContinueAsGuest, useEnterAccount } from '@/api/auth';
import { describeError, NetworkError, TimeoutError } from '@/api/errors';
import { useSession } from '@/api/session';
import { checkPassword, looksLikeEmail, PASSWORD_MAX } from '@/lib/password';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import logo from '../../assets/icon.png';
import { PasswordField, TextField } from './Field';
import { PasswordRules } from './PasswordRules';
import { FormScreen } from './Screen';
import { AppText, Card, IconButton, Notice, PrimaryButton, SecondaryButton, Segmented } from './ui';

type Mode = 'login' | 'register';
const MODES: { value: Mode; label: string }[] = [
  { value: 'login', label: 'Giriş Yap' },
  { value: 'register', label: 'Kayıt Ol' },
];

/** Sign-in and sign-up. An account is optional: the guest button is always there. Whoever shows the portal replaces
 *  it once the session says so. */
export function AuthPortal({ onClose }: { onClose?: () => void }) {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  const { ended } = useSession();
  const [mode, setMode] = useState<Mode>('login');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [left, setLeft] = useState(false); // the e-mail field was left once
  const enter = useEnterAccount(mode);
  const guest = useContinueAsGuest();

  const registering = mode === 'register';
  const checks = checkPassword(password);
  const emailOk = looksLikeEmail(email);
  const ready = emailOk && (registering ? checks.every((c) => c.met) : password.length > 0);

  const submit = () => {
    if (!ready || enter.isPending) return;
    Keyboard.dismiss();
    enter.mutate({ email, password, fullName: registering ? fullName : undefined });
  };
  const edit = (set: (v: string) => void) => (v: string) => {
    set(v);
    if (enter.error) enter.reset();
  };
  const offline = enter.error instanceof NetworkError || enter.error instanceof TimeoutError;

  return (
    <FormScreen>
      {onClose ? (
        <View style={styles.close}>
          <IconButton icon="close" label="Kapat" color={t.text} onPress={onClose} />
        </View>
      ) : null}
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.body, { paddingBottom: space.xxl + insets.bottom }]}>
        <View style={styles.column}>
          <View style={styles.brand}>
            <View style={styles.logo}>
              <Image source={logo} style={styles.logoImage} accessibilityLabel="Esvex logosu" />
            </View>
            <AppText variant="largeTitle" accessibilityRole="header">
              Esvex
            </AppText>
            <AppText variant="footnote" tone="secondary" style={styles.centered}>
              Hesabınızla listeleriniz her cihazda sizinle. Hesap zorunlu değildir.
            </AppText>
          </View>

          {ended ? <Notice title="Oturumunuz sona erdi" message="Hesabınızdaki verileri görmek için yeniden giriş yapın." /> : null}

          <Card style={styles.card}>
            <Segmented
              label="Giriş veya kayıt"
              options={MODES}
              value={mode}
              fill
              onChange={(v) => {
                setMode(v);
                enter.reset();
              }}
            />
            {registering ? (
              <TextField
                label="Ad soyad (isteğe bağlı)"
                value={fullName}
                onChange={edit(setFullName)}
                placeholder="Adınız"
                autoComplete="name"
                textContentType="name"
                autoCapitalize="words"
                maxLength={100}
              />
            ) : null}
            <TextField
              label="E-posta"
              value={email}
              onChange={edit(setEmail)}
              onBlur={() => setLeft(true)}
              placeholder="ornek@eposta.com"
              error={left && email.length > 0 && !emailOk ? 'Geçerli bir e-posta adresi girin.' : undefined}
              keyboardType="email-address"
              inputMode="email"
              autoComplete="email"
              textContentType="emailAddress"
              maxLength={254}
            />
            <PasswordField
              label="Şifre"
              value={password}
              onChange={edit(setPassword)}
              fresh={registering}
              maxLength={PASSWORD_MAX}
              onSubmit={submit}
            />
            {registering ? <PasswordRules checks={checks} /> : null}
            {enter.error ? (
              <Notice {...describeError(enter.error)} onRetry={offline ? submit : undefined} busy={enter.isPending} serverLink={offline} />
            ) : null}
            <PrimaryButton
              label={enter.isPending ? 'Bekleyin…' : registering ? 'Hesap Oluştur' : 'Giriş Yap'}
              busy={enter.isPending}
              disabled={!ready}
              onPress={submit}
            />
          </Card>

          <View style={styles.or}>
            <View style={[styles.line, { backgroundColor: t.border }]} />
            <AppText variant="caption" tone="muted">
              veya
            </AppText>
            <View style={[styles.line, { backgroundColor: t.border }]} />
          </View>

          <View style={{ gap: space.md }}>
            <SecondaryButton
              label="Misafir Olarak Devam Et"
              disabled={enter.isPending || guest.isPending}
              onPress={() => guest.mutate(undefined, { onSuccess: onClose })}
            />
            <AppText variant="caption" tone="muted" style={styles.centered}>
              Tüm özellikler açıktır; listeleriniz bu cihaza bağlı kalır. Sonradan kayıt olursanız hesabınıza taşınır.
            </AppText>
          </View>
        </View>
        <Pressable accessible={false} onPress={Keyboard.dismiss} style={{ flexGrow: 1 }} />
      </ScrollView>
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  close: { position: 'absolute', top: space.xs, right: space.xs, zIndex: 1 },
  body: { flexGrow: 1, paddingHorizontal: space.lg, paddingTop: space.xxl },
  column: { width: '100%', maxWidth: 440, alignSelf: 'center', gap: space.xl },
  brand: { alignItems: 'center', gap: space.sm },
  // The picture is a round mark on a dark square: only the mark is shown, so that it fits every theme.
  logo: { width: 88, height: 88, borderRadius: 44, overflow: 'hidden', alignItems: 'center', justifyContent: 'center' },
  logoImage: { width: 108, height: 108 },
  centered: { textAlign: 'center' },
  card: { gap: space.lg, padding: space.lg },
  or: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  line: { flex: 1, height: StyleSheet.hairlineWidth },
});
