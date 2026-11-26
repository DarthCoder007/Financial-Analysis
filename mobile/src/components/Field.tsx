import { useState } from 'react';
import { StyleSheet, TextInput, type TextInputProps, View } from 'react-native';

import { tx } from '@/i18n';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { AppText, IconButton } from './ui';

/** Labelled field for a number (with its unit) or a date. */
export function Field({ label, value, onChange, placeholder, suffix, autoFocus, keyboard = 'decimal-pad' }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  suffix?: string;
  autoFocus?: boolean;
  keyboard?: 'decimal-pad' | 'numbers-and-punctuation';
}) {
  const t = useTheme();
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="footnote" tone="secondary">
        {label}
      </AppText>
      <View style={[styles.field, { backgroundColor: t.surface, borderColor: t.border }]}>
        <TextInput
          value={value}
          onChangeText={onChange}
          placeholder={placeholder}
          placeholderTextColor={t.textMuted}
          accessibilityLabel={label}
          keyboardType={keyboard}
          inputMode={keyboard === 'decimal-pad' ? 'decimal' : undefined}
          autoCorrect={false}
          autoFocus={autoFocus}
          maxLength={24}
          style={[styles.input, { color: t.text }]}
        />
        {suffix ? (
          <AppText variant="callout" tone="muted">
            {suffix}
          </AppText>
        ) : null}
      </View>
    </View>
  );
}

type TextFieldProps = { label: string; value: string; onChange: (v: string) => void; error?: string } & Omit<
  TextInputProps,
  'value' | 'onChange' | 'onChangeText' | 'style'
>;

/** Labelled field for text that is taken literally (e-mail, name). */
export function TextField({ label, value, onChange, error, ...input }: TextFieldProps) {
  const t = useTheme();
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="footnote" tone="secondary">
        {label}
      </AppText>
      <View style={[styles.field, { backgroundColor: t.bg, borderColor: error ? t.warn : t.border }]}>
        <TextInput
          autoCapitalize="none"
          autoCorrect={false}
          spellCheck={false}
          {...input}
          value={value}
          onChangeText={onChange}
          placeholderTextColor={t.textMuted}
          accessibilityLabel={label}
          style={[styles.input, { color: t.text }]}
        />
      </View>
      {error ? (
        <AppText variant="footnote" color={t.warnText} accessibilityLiveRegion="polite">
          {error}
        </AppText>
      ) : null}
    </View>
  );
}

/** `fresh`: a new password (password managers offer to create one). */
export function PasswordField({ label, value, onChange, fresh, maxLength, onSubmit }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  fresh: boolean;
  maxLength: number;
  onSubmit: () => void;
}) {
  const t = useTheme();
  const [shown, setShown] = useState(false);
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="footnote" tone="secondary">
        {label}
      </AppText>
      <View style={[styles.field, styles.withButton, { backgroundColor: t.bg, borderColor: t.border }]}>
        <TextInput
          value={value}
          onChangeText={onChange}
          secureTextEntry={!shown}
          placeholder={tx('Şifreniz', 'Your password')}
          placeholderTextColor={t.textMuted}
          accessibilityLabel={label}
          autoComplete={fresh ? 'new-password' : 'current-password'}
          textContentType={fresh ? 'newPassword' : 'password'}
          autoCapitalize="none"
          autoCorrect={false}
          spellCheck={false}
          maxLength={maxLength}
          returnKeyType="done"
          onSubmitEditing={onSubmit}
          style={[styles.input, { color: t.text }]}
        />
        <IconButton icon={shown ? 'eyeOff' : 'eye'} size={20} label={shown ? tx('Şifreyi gizle', 'Hide password') : tx('Şifreyi göster', 'Show password')} onPress={() => setShown((v) => !v)} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  field: {
    height: 50,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    gap: space.sm,
  },
  withButton: { paddingRight: 3 },
  input: { flex: 1, minWidth: 0, height: 50, fontSize: 16 },
});
