import { focusManager, QueryClientProvider } from '@tanstack/react-query';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import * as SystemUI from 'expo-system-ui';
import { useEffect, useMemo, useRef } from 'react';
import { AppState, Platform, StyleSheet } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { queryClient } from '@/api/client';
import { loadServer, useServer } from '@/api/server';
import { loadSession, useSession } from '@/api/session';
import { Optional } from '@/components/CrashGuard';
import { NotificationsHost } from '@/components/NotificationsHost';
import { ThemeFade } from '@/components/ThemeFade';
import { loadLang, useLang, useLangReady } from '@/i18n';
import { SettingsProvider, useSettings, useTheme } from '@/theme/settings';

// Must run before the first render, so it cannot wait for an effect.
async function keepSplash() {
  try {
    await SplashScreen.preventAutoHideAsync();
  } catch {
    // Without it the splash screen only hides a moment earlier.
  }
}
void keepSplash();

function ThemedStack() {
  const t = useTheme();
  const settings = useSettings();
  const server = useServer();
  const session = useSession();
  const lang = useLang();
  const langReady = useLangReady();
  const ready = settings.ready && server.ready && session.ready && langReady;
  const firstLang = useRef(lang);

  useEffect(() => {
    void loadServer();
    void loadSession();
    void loadLang();
  }, []);

  useEffect(() => {
    // Server texts (disclaimers, trend sentences, analyses) were fetched in the old language.
    if (lang !== firstLang.current) void queryClient.resetQueries();
    firstLang.current = lang;
  }, [lang]);

  useEffect(() => {
    // Root view colour behind every screen: no white flash between transitions in dark mode.
    SystemUI.setBackgroundColorAsync(t.bg).catch(() => undefined);
  }, [t.bg]);

  useEffect(() => {
    if (ready) SplashScreen.hideAsync().catch(() => undefined);
  }, [ready]);

  const navTheme = useMemo(() => {
    const base = t.mode === 'dark' ? DarkTheme : DefaultTheme;
    return {
      ...base,
      colors: { ...base.colors, background: t.bg, card: t.bg, border: t.border, text: t.text, primary: t.accent },
    };
  }, [t]);

  // The first requests must already go to the saved server, as the right user, in the saved language.
  if (!server.ready || !session.ready || !langReady) return null;
  return (
    // Keyed by language: every screen is drawn again in the new language (texts are read while rendering).
    <ThemeProvider key={lang} value={navTheme}>
      <StatusBar style={t.mode === 'dark' ? 'light' : 'dark'} />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: t.bg } }}>
        <Stack.Protected guard={session.entered} redirectTo="/welcome">
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="asset/[symbol]" />
          <Stack.Screen name="discover/[category]" />
          <Stack.Screen name="currencies" />
          <Stack.Screen name="academy" />
          <Stack.Screen name="position" options={{ presentation: 'modal' }} />
          <Stack.Screen name="holding" options={{ presentation: 'modal' }} />
          <Stack.Screen name="price-alert" options={{ presentation: 'modal' }} />
          <Stack.Screen name="digest" options={{ presentation: 'modal' }} />
          <Stack.Screen name="news-summary" options={{ presentation: 'formSheet', sheetAllowedDetents: [0.6, 1], sheetGrabberVisible: true, sheetCornerRadius: 20 }} />
          <Stack.Screen name="restore" options={{ presentation: 'modal' }} />
          <Stack.Screen name="settings" options={{ presentation: 'modal' }} />
          <Stack.Screen name="account" options={{ presentation: 'modal' }} />
        </Stack.Protected>
        <Stack.Protected guard={!session.entered} redirectTo="/">
          <Stack.Screen name="welcome" />
        </Stack.Protected>
        <Stack.Screen name="server" options={{ presentation: 'modal' }} />
      </Stack>
      <ThemeFade />
      {session.entered ? (
        <Optional>
          <NotificationsHost />
        </Optional>
      ) : null}
    </ThemeProvider>
  );
}

/** React Query only knows browser focus: tell it when the native app returns to the foreground. */
function useAppFocus() {
  useEffect(() => {
    if (Platform.OS === 'web') return;
    const sub = AppState.addEventListener('change', (state) => focusManager.setFocused(state === 'active'));
    return () => sub.remove();
  }, []);
}

export default function RootLayout() {
  useAppFocus();
  return (
    <GestureHandlerRootView style={styles.root}>
      <QueryClientProvider client={queryClient}>
        <SettingsProvider>
          <ThemedStack />
        </SettingsProvider>
      </QueryClientProvider>
    </GestureHandlerRootView>
  );
}

const styles = StyleSheet.create({ root: { flex: 1 } });
