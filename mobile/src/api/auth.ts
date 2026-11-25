import { useMutation } from '@tanstack/react-query';

import { fetchClient, queryClient } from './client';
import { getDeviceId } from './device';
import { serverUrl } from './server';
import { authClient, continueAsGuest, setClaim, signedIn, signOut } from './session';

export type Credentials = { email: string; password: string; fullName?: string };

/** The sign-in worked but the merge did not: it can be repeated at any time. */
async function repeatClaim(deviceId: string) {
  const { data } = await fetchClient.POST('/api/v1/auth/claim-guest', { params: { header: { 'X-Device-Id': deviceId } } });
  if (!data) return;
  setClaim(data);
  void queryClient.invalidateQueries();
}

/** Signs in or up. The device id lets the server move the guest's lists to the account. */
export function useEnterAccount(mode: 'login' | 'register') {
  return useMutation({
    mutationFn: async ({ email, password, fullName }: Credentials) => {
      const deviceId = await getDeviceId();
      const server = serverUrl();
      const params = { header: { 'X-Device-Id': deviceId } };
      const credentials = { email: email.trim(), password };
      const { data, error } =
        mode === 'login'
          ? await authClient().POST('/api/v1/auth/login', { params, body: credentials })
          : await authClient().POST('/api/v1/auth/register', { params, body: { ...credentials, full_name: fullName?.trim() || null } });
      if (error || !data) throw error ?? new Error('empty response');
      await signedIn(data, server);
      if (!data.guest_claim) await repeatClaim(deviceId).catch(() => undefined);
    },
    gcTime: 0, // the variables hold the password
  });
}

export function useSignOut() {
  return useMutation({ mutationFn: signOut });
}

export function useContinueAsGuest() {
  return useMutation({ mutationFn: continueAsGuest });
}
