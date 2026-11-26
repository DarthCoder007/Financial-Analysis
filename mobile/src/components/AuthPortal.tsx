import { Image } from 'expo-image';
import { useState } from 'react';
import { Keyboard, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useContinueAsGuest, useEnterAccount } from '@/api/auth';
import { describeError, NetworkError, TimeoutError } from '@/api/errors';
import { useSession } from '@/api/session';
import { tx } from '@/i18n';
import { checkPassword, looksLikeEmail, PASSWORD_MAX } from '@/lib/password';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import logo from '../../assets/icon.png';
import { PasswordField, TextField } from './Field';
import { PasswordRules } from './PasswordRules';
import { FormScreen } from './Screen';
import { AppText, Card, IconButton, Notice, PrimaryButton, SecondaryButton, Segmented } from './ui';

type Mode = 'login' | 'register';
const MODES = (): { value: Mode; label: string }[] => [
  { value: 'login', label: tx('Giriş Yap', 'Sign In') },
  { value: 'register', label: tx('Kayıt Ol', 'Sign Up') },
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
          <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={onClose} />
        </View>
      ) : null}
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.body, { paddingBottom: space.xxl + insets.bottom }]}>
        <View style={styles.column}>
          <View style={styles.brand}>
            <View style={styles.logo}>
              <Image source={logo} style={styles.logoImage} accessibilityLabel={tx('Esvex logosu', 'Esvex logo')} />
            </View>
            <AppText variant="largeTitle" accessibilityRole="header">
              Esvex
            </AppText>
            <AppText variant="footnote" tone="secondary" style={styles.centered}>
              {tx('Hesabınızla listeleriniz her cihazda sizinle. Hesap zorunlu değildir.', 'With an account your lists follow you to every device. An account is optional.')}
            </AppText>
          </View>

          {ended ? <Notice
              title={tx('Oturumunuz sona erdi', 'Your session has ended')}
              message={tx('Hesabınızdaki verileri görmek için yeniden giriş yapın.', 'Sign in again to see the data in your account.')}
            /> : null}

          <Card style={styles.card}>
            <Segmented
              label={tx('Giriş veya kayıt', 'Sign in or sign up')}
              options={MODES()}
              value={mode}
              fill
              onChange={(v) => {
                setMode(v);
                enter.reset();
              }}
            />
            {registering ? (
              <TextField
                label={tx('Ad soyad (isteğe bağlı)', 'Full name (optional)')}
                value={fullName}
                onChange={edit(setFullName)}
                placeholder={tx('Adınız', 'Your name')}
                autoComplete="name"
                textContentType="name"
                autoCapitalize="words"
                maxLength={100}
              />
            ) : null}
            <TextField
              label={tx('E-posta', 'Email')}
              value={email}
              onChange={edit(setEmail)}
              onBlur={() => setLeft(true)}
              placeholder={tx('ornek@eposta.com', 'name@example.com')}
              error={left && email.length > 0 && !emailOk ? tx('Geçerli bir e-posta adresi girin.', 'Enter a valid email address.') : undefined}
              keyboardType="email-address"
              inputMode="email"
              autoComplete="email"
              textContentType="emailAddress"
              maxLength={254}
            />
            <PasswordField
              label={tx('Şifre', 'Password')}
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
              label={enter.isPending ? tx('Bekleyin…', 'Please wait…') : registering ? tx('Hesap Oluştur', 'Create Account') : tx('Giriş Yap', 'Sign In')}
              busy={enter.isPending}
              disabled={!ready}
              onPress={submit}
            />
          </Card>

          <View style={styles.or}>
            <View style={[styles.line, { backgroundColor: t.border }]} />
            <AppText variant="caption" tone="muted">
              {tx('veya', 'or')}
            </AppText>
            <View style={[styles.line, { backgroundColor: t.border }]} />
          </View>

          <View style={{ gap: space.md }}>
            <SecondaryButton
              label={tx('Misafir Olarak Devam Et', 'Continue as Guest')}
              disabled={enter.isPending || guest.isPending}
              onPress={() => guest.mutate(undefined, { onSuccess: onClose })}
            />
            <AppText variant="caption" tone="muted" style={styles.centered}>
              {tx(
                'Tüm özellikler açıktır; listeleriniz bu cihaza bağlı kalır. Sonradan kayıt olursanız hesabınıza taşınır.',
                'Every feature is open; your lists stay on this device. If you sign up later, they move to your account.',
              )}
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
