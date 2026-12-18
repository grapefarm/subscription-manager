import type { SubscriptionCycle, SubscriptionStatus } from '../utils/format';

export interface AuthUser {
  id: string;
  email: string;
}

export interface AuthResponse {
  accessToken: string;
  refreshToken: string;
  expiresAt: string;
  user: AuthUser;
}

export interface SubscriptionItem {
  id: string;
  name: string;
  amount: number;
  currency: string;
  cycle: SubscriptionCycle;
  billingDay: number;
  billingMonth: number | null;
  category: string;
  status: SubscriptionStatus;
  remindBeforeDays: number;
  startDate: string;
  lastUsedDate: string | null;
  monthlyAverage: number;
  nextBillingDate: string;
  daysUntilBilling: number;
  yearlySavings: number;
  color?: string | null;
}

export interface SubscriptionDetail extends SubscriptionItem {
  notes: string | null;
  estimatedTotalPaid: number;
  daysSinceLastUsed: number | null;
}

export interface NextBillingSummary {
  id: string;
  name: string;
  amount: number;
  currency: string;
  nextBillingDate: string;
  daysUntilBilling: number;
}

export interface CategoryTotal {
  category: string;
  monthlyAverage: number;
  percentage: number;
}

export interface MonthlySeriesPoint {
  month: string;
  monthlyAverage: number;
}

export interface SubscriptionSummary {
  monthlyTotal: number;
  activeCount: number;
  nextBilling: NextBillingSummary | null;
  categoryTotals: CategoryTotal[];
  monthlySeries: MonthlySeriesPoint[];
  hasMixedCycles: boolean;
  monthOverMonthDelta: number | null;
}

export const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:5000';
const STORAGE_KEY = 'subman_auth';

let inFlightRefresh: Promise<AuthResponse> | null = null;
let authGeneration = 0;

export function loadStoredAuth(): AuthResponse | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as AuthResponse) : null;
  } catch {
    return null;
  }
}

export function saveStoredAuth(auth: AuthResponse | null): void {
  if (!auth) {
    authGeneration += 1;
    inFlightRefresh = null;
    localStorage.removeItem(STORAGE_KEY);
    return;
  }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(auth));
}

export function clearAuthSession(): void {
  saveStoredAuth(null);
}

export function isJwtExpired(token: string, skewSeconds = 30): boolean {
  try {
    const parts = token.split('.');
    if (parts.length !== 3 || !parts[1]) {
      return false;
    }
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const payload = JSON.parse(atob(padded)) as { exp?: unknown };
    if (typeof payload.exp !== 'number') {
      return false;
    }
    return payload.exp * 1000 <= Date.now() + skewSeconds * 1000;
  } catch {
    return false;
  }
}

export async function parseErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const data = (await res.json()) as { message?: string };
    return data.message ?? fallback;
  } catch {
    return fallback;
  }
}

export async function loginWithPassword(
  email: string,
  password: string
): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });

  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '帳號或密碼錯誤，請再試一次。'));
  }

  return (await res.json()) as AuthResponse;
}

export async function registerAccount(
  email: string,
  password: string
): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/api/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });

  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '註冊失敗，請確認電子郵件與密碼格式。'));
  }

  return (await res.json()) as AuthResponse;
}

export async function loginDemoAccount(): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/api/auth/demo`, {
    method: 'POST',
  });

  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法登入 Demo 帳號，請稍後再試。'));
  }

  return (await res.json()) as AuthResponse;
}

export class AuthExpiredError extends Error {
  constructor(message = '登入已過期，請重新登入。') {
    super(message);
    this.name = 'AuthExpiredError';
  }
}

export async function refreshAuthToken(refreshToken: string): Promise<AuthResponse> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refreshToken }),
    });
  } catch {
    throw new Error('無法連線至伺服器，請稍後重試。');
  }

  if (!res.ok) {
    if (res.status === 401 || res.status === 403) {
      throw new AuthExpiredError();
    }
    throw new Error('無法連線至伺服器，請稍後重試。');
  }

  return (await res.json()) as AuthResponse;
}

export function refreshSessionSingleFlight(
  refreshToken: string,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<AuthResponse> {
  if (inFlightRefresh) {
    return inFlightRefresh;
  }
  const gen = authGeneration;
  const currentPromise = refreshAuthToken(refreshToken)
    .then((refreshed) => {
      if (gen !== authGeneration) {
        throw new Error('登入已取消');
      }
      saveStoredAuth(refreshed);
      onAuthChanged(refreshed);
      return refreshed;
    })
    .finally(() => {
      if (inFlightRefresh === currentPromise) {
        inFlightRefresh = null;
      }
    });
  inFlightRefresh = currentPromise;
  return currentPromise;
}

export async function authorizedFetch(
  path: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void,
  init: RequestInit = {}
): Promise<Response> {
  const send = (token: string) => {
    const headers = new Headers(init.headers);
    headers.set('Authorization', `Bearer ${token}`);
    return fetch(`${API_BASE}${path}`, { ...init, headers });
  };

  let res = await send(auth.accessToken);

  if (res.status === 401) {
    const stored = loadStoredAuth();
    if (!stored) {
      onAuthChanged(null);
      throw new AuthExpiredError();
    }

    if (stored.accessToken !== auth.accessToken) {
      res = await send(stored.accessToken);
    } else {
      try {
        const refreshed = await refreshSessionSingleFlight(stored.refreshToken, onAuthChanged);
        res = await send(refreshed.accessToken);
      } catch (err: unknown) {
        if (err instanceof AuthExpiredError || !loadStoredAuth()) {
          saveStoredAuth(null);
          onAuthChanged(null);
          throw err instanceof AuthExpiredError ? err : new AuthExpiredError();
        }
        throw new Error('無法連線至伺服器，請稍後重試。');
      }
    }
  }

  if (res.status === 401) {
    saveStoredAuth(null);
    onAuthChanged(null);
    throw new AuthExpiredError();
  }

  return res;
}

export async function fetchSubscriptions(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionItem[]> {
  const res = await authorizedFetch('/api/subscriptions', auth, onAuthChanged);

  if (!res.ok) {
    throw new Error('無法載入訂閱清單，請重新登入。');
  }

  return (await res.json()) as SubscriptionItem[];
}
