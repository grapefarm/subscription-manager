import { authorizedFetch, parseErrorMessage, type AuthResponse } from './auth';

export interface GmailStatus {
  isDemo: boolean;
  connected: boolean;
  status: 'demo_disabled' | 'disconnected' | 'active' | 'revoked';
  lastScannedAt: string | null;
  lastErrorCode: string | null;
}

export async function fetchGmailStatus(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<GmailStatus> {
  const res = await authorizedFetch('/api/gmail/status', auth, onAuthChanged);
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法取得 Gmail 連結狀態。'));
  }
  return (await res.json()) as GmailStatus;
}

export async function startGmailOAuth(
  redirectUri: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<string> {
  const res = await authorizedFetch('/api/gmail/oauth/start', auth, onAuthChanged, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ redirectUri }),
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法啟動 Gmail 授權流程。'));
  }
  const data = (await res.json()) as { authorizationUrl: string };
  return data.authorizationUrl;
}

export async function completeGmailOAuth(
  code: string,
  state: string,
  redirectUri: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<GmailStatus> {
  const res = await authorizedFetch('/api/gmail/oauth/callback', auth, onAuthChanged, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code, state, redirectUri }),
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, 'Gmail 授權驗證失敗，請重新連結。'));
  }
  return (await res.json()) as GmailStatus;
}

export async function disconnectGmail(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<GmailStatus> {
  const res = await authorizedFetch('/api/gmail', auth, onAuthChanged, {
    method: 'DELETE',
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '解除 Gmail 連結失敗。'));
  }
  return (await res.json()) as GmailStatus;
}
