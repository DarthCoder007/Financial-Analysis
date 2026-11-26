import { Tabs } from 'expo-router';
import { View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { FloatingTabBar, floatingTabBarHeight } from '@/components/FloatingTabBar';
import { Icon } from '@/components/Icon';
import { RadarBanner } from '@/components/RadarBanner';
import { tx } from '@/i18n';
import { useReducedMotion } from '@/lib/motion';
import { useTheme } from '@/theme/settings';

export default function TabLayout() {
  const t = useTheme();
  const reduced = useReducedMotion();
  const barHeight = floatingTabBarHeight(useSafeAreaInsets().bottom);
  return (
    <View style={{ flex: 1, backgroundColor: t.bg }}>
      <Tabs
        tabBar={(props) => <FloatingTabBar {...props} />}
        screenOptions={{
          headerShown: false,
          sceneStyle: { backgroundColor: t.bg },
          // a short sideways shift between sections; none with "reduce motion"
          animation: reduced ? 'none' : 'shift',
        }}>
        <Tabs.Screen
          name="index"
          options={{ title: tx('Takip', 'Watchlist'), tabBarIcon: ({ color }) => <Icon name="chart" color={String(color)} /> }}
        />
        <Tabs.Screen
          name="radar"
          options={{ title: 'Radar', tabBarIcon: ({ color }) => <Icon name="radar" color={String(color)} /> }}
        />
        <Tabs.Screen
          name="news"
          options={{ title: tx('Haberler', 'News'), tabBarIcon: ({ color }) => <Icon name="news" color={String(color)} /> }}
        />
      </Tabs>
      <RadarBanner bottom={barHeight} />
    </View>
  );
}
