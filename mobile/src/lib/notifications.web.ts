/** Browsers have no local notifications here; the in-app band still works. Same API as the native file. */
export type PermissionState = 'granted' | 'undetermined' | 'denied';

export const supported = false;
export const configureForeground = (): void => undefined;
export const permission = async (): Promise<PermissionState> => 'denied';
export const requestPermission = async (): Promise<PermissionState> => 'denied';
export const enabledChoice = async (): Promise<boolean | null> => false;
export const setEnabled = async (_on: boolean): Promise<void> => undefined;
export const resume = async (): Promise<boolean> => false;
export const presentTest = async (): Promise<void> => undefined;
export const checkAlerts = async (): Promise<number> => 0;
export const defineBackgroundTask = (): void => undefined;
