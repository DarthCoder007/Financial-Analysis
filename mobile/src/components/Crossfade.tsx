import { type ReactNode, useEffect, useState } from 'react';
import { Animated, Easing, Platform, StyleSheet, View } from 'react-native';

import { useReducedMotion } from '@/lib/motion';

const DURATION_MS = 220;

function Layer({ leaving, instant, onGone, children }: { leaving: boolean; instant: boolean; onGone: () => void; children: ReactNode }) {
  const [opacity] = useState(() => new Animated.Value(instant ? 1 : 0));
  useEffect(() => {
    const fade = Animated.timing(opacity, {
      toValue: leaving ? 0 : 1,
      duration: instant ? 0 : DURATION_MS,
      easing: Easing.inOut(Easing.quad),
      useNativeDriver: Platform.OS !== 'web',
    });
    fade.start(({ finished }) => {
      if (finished && leaving) onGone();
    });
    return () => fade.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leaving]);
  return (
    <Animated.View
      style={[leaving && StyleSheet.absoluteFill, { opacity, pointerEvents: leaving ? 'none' : 'auto' }]}
      aria-hidden={leaving}
      importantForAccessibility={leaving ? 'no-hide-descendants' : 'auto'}
      accessibilityElementsHidden={leaving}>
      {children}
    </Animated.View>
  );
}

/** Fades from one content to the next when `id` changes; the height never changes. */
export function Crossfade({ id, height, children }: { id: string; height: number; children: ReactNode }) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState({ id, node: children });
  const [leaving, setLeaving] = useState<{ id: string; node: ReactNode } | null>(null);
  const [first] = useState(id);
  // The content on screen before a change is what fades out.
  if (shown.id !== id) {
    setLeaving(reduced ? null : shown);
    setShown({ id, node: children });
  } else if (shown.node !== children) {
    setShown({ id, node: children });
  }
  const layers = leaving && leaving.id !== id ? [leaving, { id, node: children }] : [{ id, node: children }];
  return (
    <View style={{ height, overflow: 'hidden' }}>
      {layers.map((layer) => (
        <Layer
          key={layer.id}
          leaving={layer.id !== id}
          instant={reduced || (layer.id === first && leaving === null)}
          onGone={() => setLeaving((cur) => (cur?.id === layer.id ? null : cur))}>
          {layer.node}
        </Layer>
      ))}
    </View>
  );
}
