import { useState } from 'react';
import { Calendar, Check, Pencil, X } from 'lucide-react';
import type { SubscriptionDetail } from '../api/auth';
import { PRESET_SERVICES } from '../data/presetServices';
import { formatCurrencyTwd } from '../utils/format';
import { BrandBadge } from './BrandBadge';

interface SubscriptionDetailModalProps {
  detail: SubscriptionDetail;
  submitting: boolean;
  onClose: () => void;
  onEdit: () => void;
  onCheckIn: () => Promise<void>;
  onConfirmCancel: () => Promise<void>;
  onReactivate: () => Promise<void>;
}

const CYCLE_LABEL: Record<SubscriptionDetail['cycle'], string> = {
  monthly: '每月',
  quarterly: '每季',
  yearly: '每年',
};

export function SubscriptionDetailModal({
  detail,
  submitting,
  onClose,
  onEdit,
  onCheckIn,
  onConfirmCancel,
  onReactivate,
}: SubscriptionDetailModalProps) {
  const [confirmingCancel, setConfirmingCancel] = useState(false);

  const preset = PRESET_SERVICES.find(
    (p) => p.name.toLowerCase() === detail.name.trim().toLowerCase()
  );

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${detail.name} 詳細資訊`}
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
    >
      <div className="w-full max-w-lg bg-surface border border-border rounded-xl p-6 shadow-pop max-h-full overflow-y-auto">
        <div className="flex items-center justify-between pb-4 border-b border-border-subtle">
          <div className="flex items-center gap-3">
            <BrandBadge name={detail.name} color={detail.color} />
            <div>
              <h2 className="font-serif text-h2 text-ink">{detail.name}</h2>
              <p className="text-caption text-ink-secondary">
                {detail.category} · {CYCLE_LABEL[detail.cycle]}扣款
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="關閉"
            className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
          >
            <X size={20} strokeWidth={1.8} />
          </button>
        </div>

        {!confirmingCancel ? (
          <div className="mt-4 space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div className="p-3 border border-border rounded-lg">
                <p className="text-caption text-ink-secondary">單期金額</p>
                <p className="mt-1 text-amount-lg text-ink tabular-nums">
                  {formatCurrencyTwd(detail.amount, detail.currency)}
                </p>
                {detail.cycle !== 'monthly' && (
                  <p className="text-caption text-ink-tertiary tabular-nums">
                    月均 {formatCurrencyTwd(detail.monthlyAverage, detail.currency)}
                  </p>
                )}
              </div>

              <div className="p-3 border border-border rounded-lg">
                <p className="text-caption text-ink-secondary">累計已付（估算）</p>
                <p className="mt-1 text-amount-lg text-ink tabular-nums">
                  {formatCurrencyTwd(detail.estimatedTotalPaid, detail.currency)}
                </p>
                <p className="text-caption text-ink-tertiary">
                  起算日 {detail.startDate}
                </p>
              </div>
            </div>

            <div className="flex items-center justify-between p-3 border border-border rounded-lg">
              <div className="flex items-center gap-2 text-body-sm text-ink">
                <Calendar size={20} strokeWidth={1.8} aria-hidden="true" />
                <span>下次扣款日：{detail.nextBillingDate}</span>
              </div>
              <span className="text-caption text-ink-secondary">
                {detail.daysUntilBilling === 0
                  ? '今天扣款'
                  : `${detail.daysUntilBilling} 天後`}
              </span>
            </div>

            <div className="flex items-center justify-between p-3 border border-border rounded-lg">
              <div>
                <p className="text-body-sm text-ink">使用記錄</p>
                <p className="text-caption text-ink-secondary">
                  {detail.daysSinceLastUsed === null
                    ? '尚未記錄使用日期'
                    : detail.daysSinceLastUsed === 0
                      ? '今天已記錄使用'
                      : `距離上次記錄使用 ${detail.daysSinceLastUsed} 天`}
                </p>
              </div>
              {detail.status === 'active' && (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={onCheckIn}
                  className="inline-flex items-center gap-1 h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer disabled:opacity-60"
                >
                  <Check size={20} strokeWidth={1.8} aria-hidden="true" />
                  <span>今天有使用</span>
                </button>
              )}
            </div>

            {detail.notes && (
              <div className="p-3 border border-border rounded-lg">
                <p className="text-caption text-ink-secondary">備註</p>
                <p className="mt-1 text-body-sm text-ink">{detail.notes}</p>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border-subtle">
              <button
                type="button"
                onClick={onEdit}
                className="inline-flex items-center gap-1 h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer"
              >
                <Pencil size={20} strokeWidth={1.8} aria-hidden="true" />
                <span>編輯</span>
              </button>

              {detail.status === 'active' ? (
                <button
                  type="button"
                  onClick={() => setConfirmingCancel(true)}
                  className="h-11 px-4 rounded-full bg-surface border border-border hover:bg-danger-bg text-danger text-label cursor-pointer"
                >
                  我想取消這個訂閱
                </button>
              ) : (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={onReactivate}
                  className="h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
                >
                  重新啟用
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            <div className="p-4 rounded-lg bg-danger-bg border border-border">
              <p className="text-h3 text-danger tabular-nums">
                取消後每個月省 {formatCurrencyTwd(detail.monthlyAverage, detail.currency)}，一年省{' '}
                {formatCurrencyTwd(detail.yearlySavings, detail.currency)}。
              </p>
              <p className="mt-2 text-body-sm text-ink">
                本產品無法直接幫你退訂，請到官方頁面完成取消，再回來按「我已在官方取消」。
              </p>
            </div>

            <div className="p-4 rounded-lg border border-border">
              <p className="text-label text-ink mb-2">官方取消步驟說明</p>
              <p className="text-body-sm text-ink-secondary">
                {preset?.cancelSteps ??
                  '請登入該服務的官方網站或應用程式商店訂閱管理頁面，找到對應方案後選擇取消續訂。'}
              </p>
            </div>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setConfirmingCancel(false)}
                className="h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer"
              >
                先不要
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={onConfirmCancel}
                className="h-11 px-5 rounded-full bg-danger text-ink-inverse text-label cursor-pointer disabled:opacity-60"
              >
                {submitting ? '處理中...' : '我已在官方取消'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
