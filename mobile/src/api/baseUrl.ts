/** Pure API address resolution (no React Native imports, so it can be checked in plain Node). */

const PORT = 8000;
const LOOPBACK = /^(localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|::1)$/i;

export type BaseUrlInput = {
  platform: string;
  /** EXPO_PUBLIC_API_URL */
  envUrl?: string;
  /** Web only: window.location */
  page?: { protocol: string; hostname: string };
  /** Metro address as seen by the device, e.g. "192.168.1.20:8081" */
  hostUri?: string | null;
};

/** "192.168.1.20:8081" | "exp://host:8081/--/x" | "[fe80::1]:8081" -> bare host. */
export function hostOf(uri: string | null | undefined): string | null {
  if (!uri) return null;
  const authority = uri.trim().replace(/^[a-z][a-z\d+.-]*:\/\//i, '').split(/[/?#]/)[0] ?? '';
  const bare = authority.slice(authority.lastIndexOf('@') + 1);
  const v6 = /^\[([^\]]+)\]/.exec(bare);
  const host = v6 ? v6[1] : bare.split(':')[0];
  return host || null;
}

export function isLoopback(host: string | null): boolean {
  return host !== null && LOOPBACK.test(host);
}

const formatHost = (host: string) => (host.includes(':') ? `[${host}]` : host);

export function resolveBaseUrl({ platform, envUrl, page, hostUri }: BaseUrlInput): string {
  const env = envUrl?.trim().replace(/\/+$/, '');
  if (platform === 'web') {
    if (env) return env;
    return page ? `${page.protocol}//${formatHost(page.hostname)}:${PORT}` : `http://localhost:${PORT}`;
  }

  const devHost = hostOf(hostUri);
  if (env) {
    // On a phone "localhost" is the phone itself: keep scheme/port but point at the dev machine.
    const envHost = hostOf(env);
    if (devHost && !isLoopback(devHost) && isLoopback(envHost)) {
      const port = /:(\d+)(?:\/|$)/.exec(env.replace(/^[a-z]+:\/\//i, ''))?.[1] ?? String(PORT);
      return `http://${formatHost(devHost)}:${port}`;
    }
    return env;
  }
  return devHost ? `http://${formatHost(devHost)}:${PORT}` : `http://localhost:${PORT}`;
}
