import { type ReactNode, useState } from 'react';
import { Animated, Platform, Pressable, type PressableProps, type StyleProp, type ViewStyle } from 'react-native';

import { useReducedMotion } from '@/lib/motion';

const NATIVE = Platform.OS !== 'web';

/** A spring towards `to` and back: the press feedback of buttons, chips and tabs. */
export function usePressScale(to = 0.96) {
  const reduced = useReducedMotion();
  const [scale] = useState(() => new Animated.Value(1));
  const spring = (toValue: number) =>
    Animated.spring(scale, { toValue, useNativeDriver: NATIVE, speed: 40, bounciness: toValue === 1 ? 8 : 0 }).start();
  return {
    scale,
    onPressIn: () => {
      if (!reduced) spring(to);
    },
    onPressOut: () => {
      if (!reduced) spring(1);
    },
  };
}

/**
 * Pressable that shrinks slightly while pressed and springs back. The transform sits on a wrapper so that the press style
 * of the pressable (opacity, background) keeps working; `outerStyle` carries layout that the wrapper must take (flex).
 * With "reduce motion" on, nothing moves.
 */
export function PressScale({
  to = 0.96,
  outerStyle,
  children,
  onPressIn,
  onPressOut,
  ...rest
}: Omit<PressableProps, 'children'> & { to?: number; outerStyle?: StyleProp<ViewStyle>; children: ReactNode }) {
  const press = usePressScale(to);
  return (
    <Animated.View style={[outerStyle, { transform: [{ scale: press.scale }] }]}>
      <Pressable
        {...rest}
        onPressIn={(e) => {
          press.onPressIn();
          onPressIn?.(e);
        }}
        onPressOut={(e) => {
          press.onPressOut();
          onPressOut?.(e);
        }}>
        {children}
      </Pressable>
    </Animated.View>
  );
}
