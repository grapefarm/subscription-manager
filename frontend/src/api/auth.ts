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
    localStorage.removeItem(STORAGE_KEY);
    return;
  }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(auth));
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

export async function refreshAuthToken(refreshToken: string): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/api/auth/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refreshToken }),
  });

  if (!res.ok) {
    throw new Error('登入已過期，請重新登入。');
  }

  return (await res.json()) as AuthResponse;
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
    try {
      const refreshed = await refreshAuthToken(auth.refreshToken);
      saveStoredAuth(refreshed);
      onAuthChanged(refreshed);
      res = await send(refreshed.accessToken);
    } catch {
      saveStoredAuth(null);
      onAuthChanged(null);
      throw new Error('登入已過期，請重新登入。');
    }
  }

  if (res.status === 401) {
    saveStoredAuth(null);
    onAuthChanged(null);
    throw new Error('登入已過期，請重新登入。');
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
