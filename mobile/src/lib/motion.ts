import { useEffect, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

/** "Reduce motion" of the device; true until the answer is known, so that nothing moves by mistake. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(true);
  useEffect(() => {
    let alive = true;
    const set = (v: boolean) => {
      if (alive) setReduced(v);
    };
    AccessibilityInfo.isReduceMotionEnabled().then(set, () => set(false));
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', set);
    return () => {
      alive = false;
      sub.remove();
    };
  }, []);
  return reduced;
}
