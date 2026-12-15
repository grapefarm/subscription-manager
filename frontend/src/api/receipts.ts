import type { SubscriptionCycle } from '../utils/format';
import {
  authorizedFetch,
  parseErrorMessage,
  type AuthResponse,
  type SubscriptionItem,
} from './auth';

export interface ParsedReceipt {
  id: string;
  provider: string;
  itemName: string;
  amount: number;
  currency: string;
  billingDate: string;
  nextBillingDate: string | null;
  gmailMessageId: string;
  rawSnippet: string;
  cycle: SubscriptionCycle;
  category: string;
  status: 'pending' | 'confirmed' | 'dismissed';
  createdAt: string;
  matchedSubscriptionId?: string | null;
  matchedExistingAmount?: number | null;
  matchedDifferentCurrency?: string | null;
}

export interface ConfirmReceiptOptions {
  category?: string;
  cycle?: SubscriptionCycle;
}

export interface ConfirmReceiptResult {
  receipt: ParsedReceipt;
  subscription: SubscriptionItem;
  mergedWithExisting: boolean;
}

export async function fetchPendingReceipts(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<ParsedReceipt[]> {
  const res = await authorizedFetch('/api/receipts?status=pending', auth, onAuthChanged);
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '無法載入待確認收據。'));
  }
  return (await res.json()) as ParsedReceipt[];
}

export async function confirmReceipt(
  id: string,
  options: ConfirmReceiptOptions,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<ConfirmReceiptResult> {
  const res = await authorizedFetch(`/api/receipts/${id}/confirm`, auth, onAuthChanged, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options),
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '確認收據失敗。'));
  }
  return (await res.json()) as ConfirmReceiptResult;
}

export async function dismissReceipt(
  id: string,
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<ParsedReceipt> {
  const res = await authorizedFetch(`/api/receipts/${id}/dismiss`, auth, onAuthChanged, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '忽略收據失敗。'));
  }
  return (await res.json()) as ParsedReceipt;
}

export async function createSampleReceipt(
  auth: AuthResponse,
  onAuthChanged: (next: AuthResponse | null) => void
): Promise<ParsedReceipt> {
  const res = await authorizedFetch('/api/receipts/sample', auth, onAuthChanged, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, '建立測試收據失敗。'));
  }
  return (await res.json()) as ParsedReceipt;
}
