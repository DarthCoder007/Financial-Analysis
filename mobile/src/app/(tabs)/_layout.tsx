import { Tabs } from 'expo-router';
import { Platform, StyleSheet } from 'react-native';

import { Icon } from '@/components/Icon';
import { useTheme } from '@/theme/settings';

export default function TabLayout() {
  const t = useTheme();
  return (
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
          // Web has no safe-area inset; give labels room so they are not clipped.
          ...(Platform.OS === 'web' ? { height: 66, paddingTop: 4, paddingBottom: 8 } : null),
        },
        tabBarActiveTintColor: t.text,
        tabBarInactiveTintColor: t.textMuted,
        tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
      }}>
      <Tabs.Screen
        name="index"
        options={{ title: 'Takip', tabBarIcon: ({ color }) => <Icon name="chart" color={String(color)} /> }}
      />
      <Tabs.Screen
        name="news"
        options={{ title: 'Haberler', tabBarIcon: ({ color }) => <Icon name="news" color={String(color)} /> }}
      />
    </Tabs>
  );
}
