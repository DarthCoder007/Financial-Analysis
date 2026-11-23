import { Tabs } from 'expo-router';
import { Platform, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon } from '@/components/Icon';
import { RadarBanner } from '@/components/RadarBanner';
import { useTheme } from '@/theme/settings';

// Explicit height, so that the banner knows where the bar starts. Web has no safe-area inset.
const BAR_HEIGHT = Platform.OS === 'web' ? 66 : 56;

export default function TabLayout() {
  const t = useTheme();
  const barHeight = BAR_HEIGHT + useSafeAreaInsets().bottom;
  return (
    <View style={{ flex: 1 }}>
      <Tabs
        screenOptions={{
          headerShown: false,
          sceneStyle: { backgroundColor: t.bg },
          tabBarStyle: {
            backgroundColor: t.bg,
            borderTopColor: t.border,
            borderTopWidth: StyleSheet.hairlineWidth,
            elevation: 0,
            shadowOpacity: 0,
            height: barHeight,
            ...(Platform.OS === 'web' ? { paddingTop: 4, paddingBottom: 8 } : null),
          },
          tabBarActiveTintColor: t.accent,
          tabBarInactiveTintColor: t.textMuted,
          tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
        }}>
        <Tabs.Screen
          name="index"
          options={{ title: 'Takip & Portföy', tabBarIcon: ({ color }) => <Icon name="chart" color={String(color)} /> }}
        />
        <Tabs.Screen
          name="radar"
          options={{ title: 'Radar', tabBarIcon: ({ color }) => <Icon name="radar" color={String(color)} /> }}
        />
        <Tabs.Screen
          name="news"
          options={{ title: 'Haberler', tabBarIcon: ({ color }) => <Icon name="news" color={String(color)} /> }}
        />
      </Tabs>
      <RadarBanner bottom={barHeight} />
    </View>
  );
}
