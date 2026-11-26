import * as SplashScreen from 'expo-splash-screen';
import { Component, type ReactNode, useEffect } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { tx } from '@/i18n';
import { clearCrash, toError, useCrash } from '@/lib/crash';
import { buildTheme, radius, space } from '@/theme/tokens';

// Plain React Native and fixed tokens only: the theme provider, the router or safe-area may be what failed.
const t = buildTheme('dark', 'greenRed');
const MESSAGE_MAX = 600;

function CrashScreen({ error, onRetry }: { error: Error; onRetry: () => void }) {
  useEffect(() => {
    // The splash screen would cover this one.
    SplashScreen.hideAsync().catch(() => undefined);
  }, []);
  return (
    <View style={styles.root}>
      <ScrollView contentContainerStyle={styles.body}>
        <Text accessibilityRole="header" style={styles.title}>
          {tx('Uygulama bir hatayla karşılaştı', 'The app ran into an error')}
        </Text>
        <Text style={styles.text}>
          {tx('Tekrar deneyin. Sorun sürerse aşağıdaki hata bilgisini iletin.', 'Try again. If it keeps happening, send the error details below.')}
        </Text>
        <View accessibilityRole="alert" style={styles.box}>
          <Text selectable style={styles.name}>
            {error.name}
          </Text>
          <Text selectable style={styles.text}>
            {error.message.slice(0, MESSAGE_MAX)}
          </Text>
        </View>
        <Pressable
          onPress={onRetry}
          accessibilityRole="button"
          style={({ pressed }) => [styles.button, pressed && { opacity: 0.7 }]}>
          <Text style={styles.buttonText}>{tx('Tekrar dene', 'Try again')}</Text>
        </Pressable>
      </ScrollView>
    </View>
  );
}

class Boundary extends Component<{ children: ReactNode; fallback: (error: Error, reset: () => void) => ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(value: unknown) {
    return { error: toError(value) };
  }

  reset = () => this.setState({ error: null });

  render() {
    return this.state.error ? this.props.fallback(this.state.error, this.reset) : this.props.children;
  }
}

/** Outermost component: shows any fatal JavaScript error on screen. */
export function CrashGuard({ children }: { children: ReactNode }) {
  const crash = useCrash();
  if (crash) return <CrashScreen error={crash} onRetry={clearCrash} />;
  return <Boundary fallback={(error, reset) => <CrashScreen error={error} onRetry={reset} />}>{children}</Boundary>;
}

/** Optional parts (notifications): when they fail, the app goes on without them. */
export function Optional({ children }: { children: ReactNode }) {
  return <Boundary fallback={() => null}>{children}</Boundary>;
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: t.bg },
  body: { flexGrow: 1, justifyContent: 'center', padding: space.xl, gap: space.lg },
  title: { color: t.text, fontSize: 22, fontWeight: '700' },
  text: { color: t.textSecondary, fontSize: 15, lineHeight: 21 },
  box: { backgroundColor: t.surfaceAlt, borderRadius: radius.lg, padding: space.lg, gap: space.sm },
  name: { color: t.warnText, fontSize: 15, fontWeight: '700' },
  button: { minHeight: 50, borderRadius: radius.lg, backgroundColor: t.text, alignItems: 'center', justifyContent: 'center' },
  buttonText: { color: t.inverse, fontSize: 17, fontWeight: '600' },
});
