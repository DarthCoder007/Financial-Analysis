import createFetchClient from 'openapi-fetch';

import { NetworkError, TimeoutError } from './errors';
import type { paths } from './schema';

/** Above the server's own budgets: 30 s news + up to two LLM calls, and 20 + 12 s for the watchlist. */
const ANALYSIS_TIMEOUT_MS = 180_000;
const TIMEOUT_MS = 45_000;

/** fetch with a deadline that covers the body: a phone that lost the network otherwise waits for
 *  minutes. The request is aborted, so a write that timed out cannot finish later on its own. */
export async function fetchWithTimeout(request: Request): Promise<Response> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (request.signal?.aborted) abort();
  request.signal?.addEventListener('abort', abort);
  let expired = false;
  const timer = setTimeout(
    () => {
      expired = true;
      abort();
    },
    request.url.includes('/analysis') ? ANALYSIS_TIMEOUT_MS : TIMEOUT_MS,
  );
  try {
    const response = await fetch(request, { signal: controller.signal });
    const body = await response.text();
    // A 204 must not have a body, not even an empty one.
    return new Response(body || null, { status: response.status, headers: { 'Content-Type': 'application/json' } });
  } catch (error) {
    if (expired) throw new TimeoutError('Request timed out');
    throw request.signal?.aborted ? error : new NetworkError('Request failed', { cause: error });
  } finally {
    clearTimeout(timer);
    request.signal?.removeEventListener('abort', abort);
  }
}

export type ApiClient = ReturnType<typeof createFetchClient<paths>>;

/** One client per address; openapi-fetch fixes its base URL when created. */
export function clientPool(fetcher: (request: Request) => Promise<Response>): (baseUrl: string) => ApiClient {
  const clients = new Map<string, ApiClient>();
  return (baseUrl) => {
    let client = clients.get(baseUrl);
    if (!client) {
      client = createFetchClient<paths>({ baseUrl, fetch: fetcher });
      clients.set(baseUrl, client);
    }
    return client;
  };
}
