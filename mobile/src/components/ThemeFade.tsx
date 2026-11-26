import { useEffect, useRef, useState } from 'react';
import { Animated, Easing, Platform, StyleSheet } from 'react-native';

import { useReducedMotion } from '@/lib/motion';
import { useTheme } from '@/theme/settings';

const DURATION_MS = 360;

/**
 * Smooth theme change: when the theme changes, a layer in the old background colour covers the screen and fades away,
 * so the new colours appear gradually instead of all at once. Never takes touches; skipped with "reduce motion".
 */
export function ThemeFade() {
  const t = useTheme();
  const reduced = useReducedMotion();
  const previous = useRef<{ name: string; bg: string } | null>(null);
  const [cover, setCover] = useState<string | null>(null);
  const [opacity] = useState(() => new Animated.Value(0));

  useEffect(() => {
    const before = previous.current;
    previous.current = { name: t.name, bg: t.bg };
    if (!before || before.name === t.name || reduced) return;
    setCover(before.bg);
    opacity.setValue(1);
    Animated.timing(opacity, {
      toValue: 0,
      duration: DURATION_MS,
      easing: Easing.out(Easing.quad),
      useNativeDriver: Platform.OS !== 'web',
    }).start(({ finished }) => {
      if (finished) setCover(null);
    });
  }, [t.name, t.bg, reduced, opacity]);

  if (!cover) return null;
  return <Animated.View pointerEvents="none" style={[StyleSheet.absoluteFill, { backgroundColor: cover, opacity }]} />;
}
