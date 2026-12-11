import type { SubscriptionCycle } from '../utils/subscriptionMath';
import {
  authorizedFetch,
  parseErrorMessage,
  type AuthResponse,
  type SubscriptionDetail,
  type SubscriptionItem,
} from './auth';

export interface SaveSubscriptionInput {
  name: string;
  amount: number;
  currency?: string;
  cycle: SubscriptionCycle;
  billingDay: number;
  billingMonth: number | null;
  category: string;
  remindBeforeDays?: number;
}

export async function fetchSubscriptionDetail(
  id: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionDetail> {
  const res = await authorizedFetch(`/api/subscriptions/${id}`, auth, onAuthChanged);
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法載入訂閱詳細資料。'));
  }
  return (await res.json()) as SubscriptionDetail;
}

export async function createSubscription(
  input: SaveSubscriptionInput,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionItem> {
  const res = await authorizedFetch('/api/subscriptions', auth, onAuthChanged, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '新增訂閱失敗，請檢查欄位內容。'));
  }
  return (await res.json()) as SubscriptionItem;
}

export async function updateSubscription(
  id: string,
  input: SaveSubscriptionInput,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionItem> {
  const res = await authorizedFetch(`/api/subscriptions/${id}`, auth, onAuthChanged, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '更新訂閱失敗，請檢查欄位內容。'));
  }
  return (await res.json()) as SubscriptionItem;
}

export async function cancelSubscription(
  id: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionItem> {
  const res = await authorizedFetch(`/api/subscriptions/${id}/cancel`, auth, onAuthChanged, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '取消訂閱失敗。'));
  }
  return (await res.json()) as SubscriptionItem;
}

export async function reactivateSubscription(
  id: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionItem> {
  const res = await authorizedFetch(`/api/subscriptions/${id}/reactivate`, auth, onAuthChanged, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '重新啟用失敗。'));
  }
  return (await res.json()) as SubscriptionItem;
}

export async function checkInSubscription(
  id: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionDetail> {
  const res = await authorizedFetch(`/api/subscriptions/${id}/check-in`, auth, onAuthChanged, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '打卡失敗。'));
  }
  return (await res.json()) as SubscriptionDetail;
}
