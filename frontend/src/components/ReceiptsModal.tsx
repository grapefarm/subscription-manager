import { CircleCheck, Inbox, X } from 'lucide-react';
import type { ParsedReceipt } from '../api/receipts';
import { formatCurrencyTwd } from '../utils/format';

interface ReceiptsModalProps {
  receipts: ParsedReceipt[];
  submittingId: string | null;
  onClose: () => void;
  onConfirm: (id: string) => Promise<void>;
  onDismiss: (id: string) => Promise<void>;
}

export function ReceiptsModal({
  receipts,
  submittingId,
  onClose,
  onConfirm,
  onDismiss,
}: ReceiptsModalProps) {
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

                  <p className="text-body-sm text-ink-secondary bg-surface-hover p-3 rounded-md">
                    {receipt.rawSnippet}
                  </p>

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
                      onClick={() => void onConfirm(receipt.id)}
                      className="h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
                    >
                      {busy ? '寫入中...' : '確認寫入'}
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
