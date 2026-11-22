import type { ReactNode } from 'react';
import { View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { AppText } from './ui';

export function Screen({ children }: { children: ReactNode }) {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  return <View style={{ flex: 1, backgroundColor: t.bg, paddingTop: insets.top }}>{children}</View>;
}

export function LargeHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: ReactNode }) {
  return (
    <View
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        paddingLeft: space.xl,
        paddingRight: space.sm,
        paddingTop: space.md,
        paddingBottom: space.sm,
        gap: space.xs,
      }}>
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

export function Disclaimer({ text }: { text: string }) {
  const t = useTheme();
  return (
    <View
      accessibilityRole="text"
      style={{ borderRadius: 14, padding: space.lg, backgroundColor: t.surfaceAlt, gap: space.xs }}>
      <AppText variant="caption" style={{ fontWeight: '700' }}>
        Yasal uyarı
      </AppText>
      <AppText variant="footnote" tone="secondary">
        {text}
      </AppText>
    </View>
  );
}
