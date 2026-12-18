import { useState, type FormEvent } from 'react';
import { Check, Search, X } from 'lucide-react';
import {
  PRESET_SERVICES,
  SUBSCRIPTION_CATEGORIES,
  type PresetService,
} from '../data/presetServices';
import type { SubscriptionDetail, SubscriptionItem } from '../api/auth';
import type { SaveSubscriptionInput } from '../api/subscriptions';
import { formatCurrencyTwd, type SubscriptionCycle } from '../utils/format';
import type { QuickAddDraft } from '../utils/quickAddParser';
import { BADGE_COLOR_OPTIONS, BrandBadge } from './BrandBadge';

interface SubscriptionFormModalProps {
  initialItem?: SubscriptionItem | SubscriptionDetail | null;
  draft?: QuickAddDraft | null;
  submitting: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (input: SaveSubscriptionInput) => Promise<void>;
}

export function SubscriptionFormModal({
  initialItem,
  draft,
  submitting,
  error,
  onClose,
  onSubmit,
}: SubscriptionFormModalProps) {
  const isEditing = Boolean(initialItem);
  const hasDraft = Boolean(draft);
  const [step, setStep] = useState<'search' | 'form'>(isEditing || hasDraft ? 'form' : 'search');
  const [query, setQuery] = useState('');
  const [fromPreset, setFromPreset] = useState(false);

  const initialNotes =
    initialItem && 'notes' in initialItem ? (initialItem.notes ?? '') : '';

  const [name, setName] = useState(initialItem?.name ?? draft?.name ?? '');
  const [amount, setAmount] = useState(
    initialItem ? String(initialItem.amount) : (draft?.amount ?? '')
  );
  const [cycle, setCycle] = useState<SubscriptionCycle>(
    initialItem?.cycle ?? draft?.cycle ?? 'monthly'
  );
  const [billingDay, setBillingDay] = useState(
    String(initialItem?.billingDay ?? draft?.billingDay ?? 15)
  );
  const [billingMonth, setBillingMonth] = useState(String(initialItem?.billingMonth ?? 1));
  const [category, setCategory] = useState(initialItem?.category ?? draft?.category ?? '影音');
  const [remindBeforeDays, setRemindBeforeDays] = useState(
    String(initialItem?.remindBeforeDays ?? 3)
  );
  const [notes, setNotes] = useState(initialNotes);
  const [color, setColor] = useState<string | null>(initialItem?.color ?? null);
  const [validationError, setValidationError] = useState<string | null>(null);

  const filteredPresets = PRESET_SERVICES.filter((service) =>
    service.name.toLowerCase().includes(query.trim().toLowerCase())
  );

  function handleSelectPreset(preset: PresetService) {
    setName(preset.name);
    setAmount(String(preset.defaultAmount));
    setCycle(preset.cycle);
    setCategory(preset.category);
    setFromPreset(true);
    setStep('form');
  }

  function handleCustomNew() {
    setName(query.trim());
    setFromPreset(false);
    setStep('form');
  }

  const effectiveCurrency = initialItem?.currency?.trim() || 'TWD';

  async function handleFormSubmit(event: FormEvent) {
    event.preventDefault();
    setValidationError(null);

    const parsedAmount = Number(amount);
    const parsedDay = Number(billingDay);
    const parsedMonth = cycle === 'yearly' ? Number(billingMonth) : null;
    const parsedRemind = Number(remindBeforeDays);
    const trimmedNotes = notes.trim();

    if (!name.trim()) {
      setValidationError('請輸入服務名稱。');
      return;
    }

    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setValidationError('請輸入大於 0 的金額。');
      return;
    }

    if (!Number.isInteger(parsedDay) || parsedDay < 1 || parsedDay > 31) {
      setValidationError('扣款日請輸入 1 到 31 的整數。');
      return;
    }

    if (cycle === 'yearly' && (!parsedMonth || parsedMonth < 1 || parsedMonth > 12)) {
      setValidationError('年繳請選擇 1 到 12 月。');
      return;
    }

    if (trimmedNotes.length > 200) {
      setValidationError('備註最多 200 字。');
      return;
    }

    await onSubmit({
      name: name.trim(),
      amount: parsedAmount,
      currency: effectiveCurrency,
      cycle,
      billingDay: parsedDay,
      billingMonth: parsedMonth,
      category,
      remindBeforeDays: Number.isFinite(parsedRemind) ? parsedRemind : 3,
      notes: trimmedNotes ? trimmedNotes : null,
      color,
    });
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={isEditing ? '編輯訂閱' : '新增訂閱'}
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
    >
      <div className="w-full max-w-lg bg-surface border border-border rounded-xl p-6 shadow-pop max-h-full overflow-y-auto">
        <div className="flex items-center justify-between pb-4 border-b border-border-subtle">
          <h2 className="font-serif text-h2 text-ink">
            {isEditing ? '編輯訂閱' : step === 'search' ? '搜尋常見服務' : '填寫訂閱資訊'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉"
            className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
          >
            <X size={20} strokeWidth={1.8} />
          </button>
        </div>

        {step === 'search' ? (
          <div className="mt-4 space-y-4">
            <div>
              <label htmlFor="preset-search" className="block text-label text-ink mb-2">
                輸入服務名稱
              </label>
              <div className="relative flex items-center">
                <Search
                  size={20}
                  strokeWidth={1.8}
                  className="absolute left-3 text-ink-tertiary pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id="preset-search"
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="例如：Netflix、Spotify"
                  className="w-full h-11 pl-10 pr-3 bg-surface border border-border rounded-md text-body text-ink placeholder:text-ink-tertiary focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                />
              </div>
            </div>

            <ul className="divide-y divide-border-subtle max-h-64 overflow-y-auto border border-border rounded-md">
              {filteredPresets.map((preset) => (
                <li key={preset.id}>
                  <button
                    type="button"
                    onClick={() => handleSelectPreset(preset)}
                    className="w-full flex items-center justify-between px-3 py-3 hover:bg-surface-hover text-left cursor-pointer"
                  >
                    <div className="flex items-center gap-3">
                      <BrandBadge name={preset.name} />
                      <div>
                        <p className="text-body font-medium text-ink">{preset.name}</p>
                        <p className="text-caption text-ink-secondary">
                          {preset.category} · 常見方案，可自行修改
                        </p>
                      </div>
                    </div>
                    <span className="text-amount text-ink tabular-nums">
                      {formatCurrencyTwd(preset.defaultAmount)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>

            <button
              type="button"
              onClick={handleCustomNew}
              className="w-full h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer"
            >
              找不到？自己新增
            </button>
          </div>
        ) : (
          <form onSubmit={handleFormSubmit} className="mt-4 space-y-4">
            {fromPreset && (
              <p className="text-caption text-ink-secondary bg-surface-subtle px-3 py-2 rounded-md">
                已帶入常見方案金額，可依實際帳單自行修改。
              </p>
            )}

            {hasDraft && !isEditing && (
              <p className="text-caption text-ink-secondary bg-surface-subtle px-3 py-2 rounded-md">
                {draft?.matched
                  ? '已從快速輸入帶入草稿，請確認週期與提醒設定後儲存。'
                  : '已帶入輸入文字，請補齊金額與扣款資訊。'}
              </p>
            )}

            <div>
              <label htmlFor="sub-name" className="block text-label text-ink mb-2">
                服務名稱
              </label>
              <input
                id="sub-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Netflix"
                className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="sub-amount" className="block text-label text-ink mb-2">
                  金額（{effectiveCurrency}）
                </label>
                <input
                  id="sub-amount"
                  type="number"
                  step="0.01"
                  min="1"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="390"
                  className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink tabular-nums focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                />
              </div>

              <div>
                <label htmlFor="sub-cycle" className="block text-label text-ink mb-2">
                  扣款週期
                </label>
                <select
                  id="sub-cycle"
                  value={cycle}
                  onChange={(e) => setCycle(e.target.value as SubscriptionCycle)}
                  className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                >
                  <option value="monthly">每月</option>
                  <option value="quarterly">每季</option>
                  <option value="yearly">每年</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="sub-day" className="block text-label text-ink mb-2">
                  扣款日（1–31）
                </label>
                <input
                  id="sub-day"
                  type="number"
                  min="1"
                  max="31"
                  required
                  value={billingDay}
                  onChange={(e) => setBillingDay(e.target.value)}
                  className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink tabular-nums focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                />
              </div>

              {cycle === 'yearly' ? (
                <div>
                  <label htmlFor="sub-month" className="block text-label text-ink mb-2">
                    扣款月份（1–12）
                  </label>
                  <input
                    id="sub-month"
                    type="number"
                    min="1"
                    max="12"
                    required
                    value={billingMonth}
                    onChange={(e) => setBillingMonth(e.target.value)}
                    className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink tabular-nums focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                  />
                </div>
              ) : (
                <div>
                  <label htmlFor="sub-category" className="block text-label text-ink mb-2">
                    分類
                  </label>
                  <select
                    id="sub-category"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                  >
                    {SUBSCRIPTION_CATEGORIES.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            {cycle === 'yearly' && (
              <div>
                <label htmlFor="sub-category-yearly" className="block text-label text-ink mb-2">
                  分類
                </label>
                <select
                  id="sub-category-yearly"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                >
                  {SUBSCRIPTION_CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <span className="block text-label text-ink mb-2">圖示顏色</span>
              <div role="group" aria-label="圖示顏色" className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  aria-pressed={color === null}
                  onClick={() => setColor(null)}
                  className={`h-9 px-3 rounded-full text-label border cursor-pointer transition-colors ${
                    color === null
                      ? 'bg-surface-subtle border-primary text-ink'
                      : 'bg-surface border-border text-ink-secondary hover:bg-surface-hover'
                  }`}
                >
                  自動
                </button>
                {BADGE_COLOR_OPTIONS.map((option) => {
                  const selected = color === option.id;
                  return (
                    <button
                      key={option.id}
                      type="button"
                      aria-label={`顏色：${option.label}`}
                      aria-pressed={selected}
                      onClick={() => setColor(option.id)}
                      className={`inline-flex items-center justify-center w-9 h-9 rounded-full text-ink-inverse cursor-pointer transition-transform ${option.bgClass} ${
                        selected ? 'ring-2 ring-offset-2 ring-primary scale-105' : 'hover:opacity-90'
                      }`}
                    >
                      {selected && <Check size={16} strokeWidth={2.4} aria-hidden="true" />}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <label htmlFor="sub-remind" className="block text-label text-ink mb-2">
                扣款前幾天提醒
              </label>
              <input
                id="sub-remind"
                type="number"
                min="0"
                max="30"
                value={remindBeforeDays}
                onChange={(e) => setRemindBeforeDays(e.target.value)}
                className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink tabular-nums focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
              />
            </div>

            <div>
              <label htmlFor="sub-notes" className="block text-label text-ink mb-2">
                備註（選填，最多 200 字）
              </label>
              <textarea
                id="sub-notes"
                rows={2}
                maxLength={200}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="例如：家庭方案分帳、刷哪張卡"
                className="w-full p-3 bg-surface border border-border rounded-md text-body text-ink placeholder:text-ink-tertiary focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
              />
            </div>

            {(validationError || error) && (
              <p role="alert" className="text-caption text-danger">
                {validationError ?? error}
              </p>
            )}

            <div className="flex items-center justify-end gap-3 pt-2">
              {!isEditing && (
                <button
                  type="button"
                  onClick={() => setStep('search')}
                  className="h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer"
                >
                  回上一步
                </button>
              )}
              <button
                type="button"
                onClick={onClose}
                className="h-11 px-4 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
              >
                {submitting ? '儲存中...' : '儲存'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
