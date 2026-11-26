import { router } from 'expo-router';
import { type ReactNode, useState } from 'react';
import { KeyboardAvoidingView, Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { tx } from '@/i18n';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { DaisyCorner } from './Botanical';
import { AppText, IconButton } from './ui';

export function Screen({ children }: { children: ReactNode }) {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View style={{ flex: 1, overflow: 'hidden', backgroundColor: t.bg, paddingTop: insets.top }}>
      <DaisyCorner corner="topRight" size={168} low />
      <DaisyCorner corner="bottomLeft" size={148} />
      {children}
    </View>
  );
}

/** Screen with a form. Edge-to-edge Android windows are not resized for the keyboard, so it would cover the buttons. */
export function FormScreen({ children }: { children: ReactNode }) {
  return (
    <Screen>
      <KeyboardAvoidingView behavior="padding" style={{ flex: 1 }}>
        {children}
      </KeyboardAvoidingView>
    </Screen>
  );
}

export function LargeHeader({ title, subtitle, left, right }: { title: string; subtitle?: string; left?: ReactNode; right?: ReactNode }) {
  return (
    <View
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        paddingLeft: left ? space.sm : space.xl,
        paddingRight: space.sm,
        paddingTop: space.md,
        paddingBottom: space.sm,
        gap: space.xs,
      }}>
      {left}
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="largeTitle" accessibilityRole="header">
          {title}
        </AppText>
        {subtitle ? (
          <AppText variant="footnote" tone="muted">
            {subtitle}
          </AppText>
        ) : null}
      </View>
      {right}
    </View>
  );
}

/** Screens that were opened from another one. */
export function BackHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <LargeHeader
      title={title}
      subtitle={subtitle}
      left={<IconButton icon="back" label={tx('Geri', 'Back')} onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))} />}
    />
  );
}

/** Short form for list screens; two lines, so that "not investment advice" stays readable. A tap shows all of it. */
export function DisclaimerLine({ text }: { text: string | undefined }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  return (
    <Pressable
      onPress={() => setOpen((v) => !v)}
      accessibilityRole="button"
      accessibilityState={{ expanded: open }}
      accessibilityLabel={`${tx('Yasal uyarı', 'Legal notice')}. ${text}`}
      hitSlop={14}>
      <AppText variant="caption" tone="muted" numberOfLines={open ? undefined : 2}>
        {text}
      </AppText>
    </Pressable>
  );
}

export function Disclaimer({ text }: { text: string }) {
  const t = useTheme();
  return (
    <View
      accessibilityRole="text"
      style={{ borderRadius: 14, padding: space.lg, backgroundColor: t.surfaceAlt, gap: space.xs }}>
      <AppText variant="caption" style={{ fontWeight: '700' }}>
        {tx('Yasal uyarı', 'Legal notice')}
      </AppText>
      <AppText variant="footnote" tone="secondary">
        {text}
      </AppText>
    </View>
  );
}
