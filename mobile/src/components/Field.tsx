import { StyleSheet, TextInput, View } from 'react-native';

import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { AppText } from './ui';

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
  input: { flex: 1, minWidth: 0, height: 50, fontSize: 16 },
});
