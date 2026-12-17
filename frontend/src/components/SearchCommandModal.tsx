import { useState } from 'react';
import { ChevronRight, Search, X } from 'lucide-react';
import type { SubscriptionItem } from '../api/auth';
import { formatCurrencyTwd } from '../utils/format';
import { BrandBadge } from './BrandBadge';

interface SearchCommandModalProps {
  subscriptions: SubscriptionItem[];
  onClose: () => void;
  onSelect: (item: SubscriptionItem) => void;
}

export function SearchCommandModal({
  subscriptions,
  onClose,
  onSelect,
}: SearchCommandModalProps) {
  const [query, setQuery] = useState('');
  const normalized = query.trim().toLowerCase();

  const results = subscriptions.filter(
    (item) =>
      item.name.toLowerCase().includes(normalized) ||
      item.category.toLowerCase().includes(normalized)
  );

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="快速搜尋訂閱"
      className="fixed inset-0 z-50 flex items-start justify-center bg-ink/40 p-4 pt-16"
    >
      <div className="w-full max-w-xl bg-surface border border-border rounded-xl p-4 shadow-pop max-h-full overflow-y-auto">
        <div className="flex items-center gap-3 pb-3 border-b border-border-subtle">
          <Search size={20} strokeWidth={1.8} className="text-ink-tertiary shrink-0" aria-hidden="true" />
          <input
            type="text"
            autoFocus
            aria-label="搜尋訂閱名稱或分類"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜尋訂閱名稱或分類..."
            className="flex-1 bg-transparent text-body text-ink placeholder:text-ink-tertiary focus:outline-none"
          />
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉搜尋"
            className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
          >
            <X size={20} strokeWidth={1.8} />
          </button>
        </div>

        <ul className="mt-2 divide-y divide-border-subtle max-h-80 overflow-y-auto">
          {results.length === 0 ? (
            <li className="py-6 text-center text-body-sm text-ink-secondary">
              找不到符合「{query}」的訂閱
            </li>
          ) : (
            results.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => {
                    onSelect(item);
                    onClose();
                  }}
                  className="w-full flex items-center justify-between py-3 px-2 hover:bg-surface-hover text-left cursor-pointer"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <BrandBadge name={item.name} color={item.color} />
                    <div className="min-w-0">
                      <p className="text-body font-medium text-ink truncate">{item.name}</p>
                      <p className="text-caption text-ink-secondary">
                        {item.category} · {item.nextBillingDate}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-amount text-ink tabular-nums">
                      {formatCurrencyTwd(item.amount, item.currency)}
                    </span>
                    <ChevronRight size={20} strokeWidth={1.8} className="text-ink-tertiary" aria-hidden="true" />
                  </div>
                </button>
              </li>
            ))
          )}
        </ul>
      </div>
    </div>
  );
}
