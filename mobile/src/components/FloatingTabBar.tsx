import type { BottomTabBarProps } from 'expo-router/js-tabs';
import { useEffect, useState } from 'react';
import { Animated, Platform, StyleSheet, View } from 'react-native';

import { useReducedMotion } from '@/lib/motion';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { PressScale } from './PressScale';
import { AppText } from './ui';

const PILL_HEIGHT = 60;
const PAD = 5;
const TOP = 6;

/** Full height of the bar, from the bottom edge of the screen; the radar banner floats right above it. */
export function floatingTabBarHeight(bottomInset: number): number {
  return TOP + PILL_HEIGHT + Math.max(bottomInset, space.md);
}

/**
 * Floating pill tab bar: the three main sections in a rounded, lightly shadowed bar with a sliding pill in the accent colour
 * of the theme behind the active tab. It takes its own height in the layout (the screens end above it), so no screen
 * scrolls under it.
 */
export function FloatingTabBar({ state, descriptors, emitter, navigateToTab, insets }: BottomTabBarProps) {
  const t = useTheme();
  const reduced = useReducedMotion();
  const [width, setWidth] = useState(0);
  const [slide] = useState(() => new Animated.Value(state.index));
  const count = state.routes.length;
  const slot = width > 0 ? (width - PAD * 2) / count : 0;

  useEffect(() => {
    if (reduced) {
      slide.setValue(state.index);
      return;
    }
    Animated.spring(slide, {
      toValue: state.index,
      useNativeDriver: Platform.OS !== 'web',
      speed: 18,
      bounciness: 6,
    }).start();
  }, [state.index, reduced, slide]);

  return (
    <View style={{ backgroundColor: t.bg, paddingHorizontal: space.lg, paddingTop: TOP, paddingBottom: Math.max(insets.bottom, space.md) }}>
      <View
        role="tablist"
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        style={[
          styles.pill,
          { backgroundColor: t.surface, borderColor: t.border, boxShadow: `0 6px 20px ${t.shadow}` },
        ]}>
        {slot > 0 ? (
          <Animated.View
            pointerEvents="none"
            style={[
              styles.indicator,
              {
                width: slot,
                backgroundColor: t.accentSoft,
                borderColor: t.accent,
                transform: [{ translateX: slide.interpolate({ inputRange: [0, 1], outputRange: [0, slot] }) }],
              },
            ]}
          />
        ) : null}
        {state.routes.map((route, index) => {
          const focused = index === state.index;
          const options = descriptors[route.key]?.options;
          if (!options) return null;
          const title = typeof options.title === 'string' ? options.title : route.name;
          const color = focused ? t.accent : t.textMuted;
          const onPress = () => {
            const event = emitter.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
            if (!focused && !event.defaultPrevented) navigateToTab(route.key);
          };
          return (
            <PressScale
              key={route.key}
              to={0.92}
              outerStyle={styles.slot}
              onPress={onPress}
              onLongPress={() => emitter.emit({ type: 'tabLongPress', target: route.key })}
              accessibilityRole="tab"
              accessibilityState={{ selected: focused }}
              accessibilityLabel={title}
              style={styles.tab}>
              {options.tabBarIcon?.({ focused, color, size: 22 })}
              <AppText
                variant="caption"
                numberOfLines={1}
                color={color}
                style={{ fontSize: 11, fontWeight: focused ? '700' : '600' }}>
                {title}
              </AppText>
            </PressScale>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: 'row',
    height: PILL_HEIGHT,
    padding: PAD,
    borderRadius: radius.pill,
    borderWidth: StyleSheet.hairlineWidth,
    maxWidth: 520,
    width: '100%',
    alignSelf: 'center',
  },
  indicator: {
    position: 'absolute',
    top: PAD,
    bottom: PAD,
    left: PAD,
    borderRadius: radius.pill,
    borderWidth: StyleSheet.hairlineWidth,
  },
  slot: { flex: 1 },
  tab: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 2, paddingHorizontal: 2 },
});
