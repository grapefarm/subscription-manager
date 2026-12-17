import type { SubscriptionCycle } from '../utils/format';
import {
  authorizedFetch,
  parseErrorMessage,
  type AuthResponse,
  type SubscriptionDetail,
  type SubscriptionItem,
  type SubscriptionSummary,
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
  notes?: string | null;
  color?: string | null;
}

export interface ExportedSubscription {
  name: string;
  amount: number;
  currency: string;
  cycle: SubscriptionCycle;
  billingDay: number;
  billingMonth: number | null;
  category: string;
  status: 'active' | 'cancelled';
  remindBeforeDays: number;
  startDate: string | null;
  lastUsedDate: string | null;
  notes: string | null;
  createdAt?: string | null;
  updatedAt?: string | null;
  color?: string | null;
}

export interface SubscriptionExportPayload {
  version: number;
  exportedAt: string;
  subscriptions: ExportedSubscription[];
}

export interface ImportSubscriptionsResult {
  importedCount: number;
  skippedCount: number;
  totalCount: number;
}

export interface ReminderItem {
  id: string;
  name: string;
  amount: number;
  currency: string;
  nextBillingDate: string;
  daysUntilBilling: number;
  remindBeforeDays: number;
}

export async function fetchSubscriptionSummary(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionSummary> {
  const res = await authorizedFetch('/api/subscriptions/summary', auth, onAuthChanged);
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法載入總額摘要。'));
  }
  return (await res.json()) as SubscriptionSummary;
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

export async function exportSubscriptions(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<SubscriptionExportPayload> {
  const res = await authorizedFetch('/api/subscriptions/export', auth, onAuthChanged);
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '匯出備份失敗。'));
  }
  return (await res.json()) as SubscriptionExportPayload;
}

export async function importSubscriptions(
  subscriptions: ExportedSubscription[],
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<ImportSubscriptionsResult> {
  const res = await authorizedFetch('/api/subscriptions/import', auth, onAuthChanged, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ subscriptions }),
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '匯入備份失敗，請確認 JSON 格式。'));
  }
  return (await res.json()) as ImportSubscriptionsResult;
}

export async function fetchReminders(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<ReminderItem[]> {
  const res = await authorizedFetch('/api/subscriptions/reminders', auth, onAuthChanged);
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法載入扣款提醒。'));
  }
  return (await res.json()) as ReminderItem[];
}
