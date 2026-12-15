import { useEffect, useState } from 'react';
import { CircleCheck, Inbox, X } from 'lucide-react';
import type { ConfirmReceiptOptions, ParsedReceipt } from '../api/receipts';
import { SUBSCRIPTION_CATEGORIES } from '../data/presetServices';
import { formatCurrencyTwd, type SubscriptionCycle } from '../utils/format';

interface ReceiptsModalProps {
  receipts: ParsedReceipt[];
  submittingId: string | null;
  onClose: () => void;
  onConfirm: (id: string, options: ConfirmReceiptOptions) => Promise<void>;
  onDismiss: (id: string) => Promise<void>;
}

export function ReceiptsModal({
  receipts,
  submittingId,
  onClose,
  onConfirm,
  onDismiss,
}: ReceiptsModalProps) {
  const [edits, setEdits] = useState<
    Record<string, { cycle: SubscriptionCycle; category: string }>
  >({});

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onClose();
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  function getSelection(receipt: ParsedReceipt) {
    return (
      edits[receipt.id] ?? {
        cycle: receipt.cycle,
        category: receipt.category,
      }
    );
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="待確認收據清單"
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
    >
      <div className="w-full max-w-lg bg-surface border border-border rounded-xl p-6 shadow-pop max-h-full overflow-y-auto space-y-4">
        <div className="flex items-center justify-between pb-4 border-b border-border-subtle">
          <div className="flex items-center gap-2 text-ink">
            <Inbox size={20} strokeWidth={1.8} aria-hidden="true" />
            <h2 className="font-serif text-h2 text-ink">待確認收據</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉收據清單"
            className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
          >
            <X size={20} strokeWidth={1.8} />
          </button>
        </div>

        {receipts.length === 0 ? (
          <div className="py-8 text-center space-y-2">
            <div className="inline-flex items-center justify-center w-10 h-10 rounded-full bg-success-bg text-success">
              <CircleCheck size={20} strokeWidth={1.8} aria-hidden="true" />
            </div>
            <p className="text-body text-ink-secondary">目前沒有待確認的收據。</p>
          </div>
        ) : (
          <ul className="space-y-3">
            {receipts.map((receipt) => {
              const busy = submittingId === receipt.id;
              const selection = getSelection(receipt);
              const isExisting = receipt.matchedExistingAmount != null;

              return (
                <li
                  key={receipt.id}
                  className="p-4 rounded-xl border border-border bg-surface space-y-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="text-h3 text-ink">{receipt.itemName}</p>
                      <p className="text-caption text-ink-secondary">
                        來源：{receipt.provider} · 扣款日 {receipt.billingDate}
                        {receipt.nextBillingDate
                          ? ` · 下次 ${receipt.nextBillingDate}`
                          : ''}
                      </p>
                    </div>
                    <span className="text-amount-lg text-ink tabular-nums shrink-0">
                      {formatCurrencyTwd(receipt.amount, receipt.currency)}
                    </span>
                  </div>

                  {isExisting && receipt.matchedExistingAmount !== receipt.amount && (
                    <p className="text-body-sm font-medium text-warning bg-warning-bg px-3 py-2 rounded-md tabular-nums">
                      {formatCurrencyTwd(receipt.matchedExistingAmount!, receipt.currency)} →{' '}
                      {formatCurrencyTwd(receipt.amount, receipt.currency)}，要更新嗎？
                    </p>
                  )}

                  {isExisting && receipt.matchedExistingAmount === receipt.amount && (
                    <p className="text-body-sm text-ink-secondary bg-surface-subtle px-3 py-2 rounded-md tabular-nums">
                      已偵測到既有使用中訂閱（{formatCurrencyTwd(receipt.amount, receipt.currency)}），確認更新扣款日？
                    </p>
                  )}

                  {!isExisting && receipt.matchedDifferentCurrency && (
                    <p className="text-body-sm text-warning bg-warning-bg px-3 py-2 rounded-md">
                      已偵測到既有 {receipt.matchedDifferentCurrency} 訂閱，幣別不同不合併，確認後將另開一筆 {receipt.currency} 訂閱。
                    </p>
                  )}

                  <p className="text-body-sm text-ink-secondary bg-surface-hover p-3 rounded-md">
                    {receipt.rawSnippet}
                  </p>

                  {!isExisting && (
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label
                          htmlFor={`receipt-cycle-${receipt.id}`}
                          className="block text-caption text-ink-secondary mb-1"
                        >
                          週期
                        </label>
                        <select
                          id={`receipt-cycle-${receipt.id}`}
                          value={selection.cycle}
                          onChange={(e) =>
                            setEdits((prev) => ({
                              ...prev,
                              [receipt.id]: {
                                ...selection,
                                cycle: e.target.value as SubscriptionCycle,
                              },
                            }))
                          }
                          className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                        >
                          <option value="monthly">每月</option>
                          <option value="quarterly">每季</option>
                          <option value="yearly">每年</option>
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor={`receipt-category-${receipt.id}`}
                          className="block text-caption text-ink-secondary mb-1"
                        >
                          分類
                        </label>
                        <select
                          id={`receipt-category-${receipt.id}`}
                          value={selection.category}
                          onChange={(e) =>
                            setEdits((prev) => ({
                              ...prev,
                              [receipt.id]: {
                                ...selection,
                                category: e.target.value,
                              },
                            }))
                          }
                          className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                        >
                          {SUBSCRIPTION_CATEGORIES.map((cat) => (
                            <option key={cat} value={cat}>
                              {cat}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  )}

                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDismiss(receipt.id)}
                      className="h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer disabled:opacity-60"
                    >
                      忽略
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onConfirm(receipt.id, selection)}
                      className="h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
                    >
                      {busy ? '寫入中...' : isExisting ? '確認更新' : '確認寫入'}
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
