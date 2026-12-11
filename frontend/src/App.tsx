import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { ChevronRight, Plus, Wallet } from 'lucide-react';
import {
  fetchSubscriptions,
  loadStoredAuth,
  loginDemoAccount,
  loginWithPassword,
  registerAccount,
  saveStoredAuth,
  type AuthResponse,
  type SubscriptionDetail,
  type SubscriptionItem,
} from './api/auth';
import {
  cancelSubscription,
  checkInSubscription,
  createSubscription,
  fetchSubscriptionDetail,
  reactivateSubscription,
  updateSubscription,
  type SaveSubscriptionInput,
} from './api/subscriptions';
import { BrandBadge } from './components/BrandBadge';
import { SubscriptionDetailModal } from './components/SubscriptionDetailModal';
import { SubscriptionFormModal } from './components/SubscriptionFormModal';
import { calculateMonthlyTotal, formatCurrencyTwd } from './utils/subscriptionMath';

const CYCLE_LABEL: Record<SubscriptionItem['cycle'], string> = {
  monthly: '每月',
  quarterly: '每季',
  yearly: '每年',
};

export default function App() {
  const [auth, setAuth] = useState<AuthResponse | null>(() => loadStoredAuth());
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [subscriptions, setSubscriptions] = useState<SubscriptionItem[]>([]);
  const [loadingSubs, setLoadingSubs] = useState(false);
  const [subsError, setSubsError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'active' | 'cancelled'>('active');

  const [formOpen, setFormOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<SubscriptionItem | null>(null);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [selectedDetail, setSelectedDetail] = useState<SubscriptionDetail | null>(null);
  const [detailSubmitting, setDetailSubmitting] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const authSessionKey = auth ? `${auth.user.id}:${auth.user.email}` : null;

  const reloadSubscriptions = useCallback(async (currentAuth: AuthResponse) => {
    const items = await fetchSubscriptions(currentAuth, (nextAuth) => {
      setAuth(nextAuth);
    });
    setSubscriptions(items);
  }, []);

  useEffect(() => {
    if (!authSessionKey) {
      setSubscriptions([]);
      return;
    }

    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) {
      setSubscriptions([]);
      return;
    }

    let cancelled = false;
    setLoadingSubs(true);
    setSubsError(null);

    fetchSubscriptions(currentAuth, (nextAuth) => {
      if (!cancelled) {
        setAuth(nextAuth);
      }
    })
      .then((items) => {
        if (!cancelled) {
          setSubscriptions(items);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setSubsError(err instanceof Error ? err.message : '載入失敗');
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingSubs(false);
        }
      });

    return () => {
      cancelled = true;
    };
    // authSessionKey intentionally scopes fetches to login/logout transitions; token refresh updates state without re-fetching.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authSessionKey]);

  function showToast(message: string) {
    setToast(message);
    setTimeout(() => {
      setToast((prev) => (prev === message ? null : prev));
    }, 3000);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setAuthError(null);

    try {
      const nextAuth =
        mode === 'login'
          ? await loginWithPassword(email, password)
          : await registerAccount(email, password);
      saveStoredAuth(nextAuth);
      setAuth(nextAuth);
    } catch (err: unknown) {
      setAuthError(err instanceof Error ? err.message : '登入失敗');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemoLogin() {
    setSubmitting(true);
    setAuthError(null);

    try {
      const nextAuth = await loginDemoAccount();
      saveStoredAuth(nextAuth);
      setAuth(nextAuth);
    } catch (err: unknown) {
      setAuthError(err instanceof Error ? err.message : 'Demo 登入失敗');
    } finally {
      setSubmitting(false);
    }
  }

  function handleLogout() {
    saveStoredAuth(null);
    setAuth(null);
    setSubscriptions([]);
    setSelectedDetail(null);
    setFormOpen(false);
    setEmail('');
    setPassword('');
    setAuthError(null);
  }

  async function handleOpenDetail(item: SubscriptionItem) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    try {
      const detail = await fetchSubscriptionDetail(item.id, currentAuth, setAuth);
      setSelectedDetail(detail);
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : '無法讀取詳細資料');
    }
  }

  async function handleSaveSubscription(input: SaveSubscriptionInput) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setFormSubmitting(true);
    setFormError(null);

    try {
      if (editingItem) {
        await updateSubscription(editingItem.id, input, currentAuth, setAuth);
        showToast('已更新訂閱資料');
      } else {
        await createSubscription(input, currentAuth, setAuth);
        showToast('已新增訂閱');
      }
      await reloadSubscriptions(loadStoredAuth() ?? currentAuth);
      setFormOpen(false);
      setEditingItem(null);
    } catch (err: unknown) {
      setFormError(err instanceof Error ? err.message : '儲存失敗');
    } finally {
      setFormSubmitting(false);
    }
  }

  async function handleCheckIn() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth || !selectedDetail) return;

    setDetailSubmitting(true);
    try {
      const updated = await checkInSubscription(selectedDetail.id, currentAuth, setAuth);
      setSelectedDetail(updated);
      await reloadSubscriptions(loadStoredAuth() ?? currentAuth);
      showToast('已記錄今天有使用');
    } finally {
      setDetailSubmitting(false);
    }
  }

  async function handleConfirmCancel() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth || !selectedDetail) return;

    setDetailSubmitting(true);
    try {
      await cancelSubscription(selectedDetail.id, currentAuth, setAuth);
      await reloadSubscriptions(loadStoredAuth() ?? currentAuth);
      setSelectedDetail(null);
      showToast('已將訂閱移至已取消');
    } finally {
      setDetailSubmitting(false);
    }
  }

  async function handleReactivate() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth || !selectedDetail) return;

    setDetailSubmitting(true);
    try {
      await reactivateSubscription(selectedDetail.id, currentAuth, setAuth);
      await reloadSubscriptions(loadStoredAuth() ?? currentAuth);
      setSelectedDetail(null);
      setActiveTab('active');
      showToast('已重新啟用訂閱');
    } finally {
      setDetailSubmitting(false);
    }
  }

  const activeItems = subscriptions.filter((s) => s.status === 'active');
  const cancelledItems = subscriptions.filter((s) => s.status === 'cancelled');
  const displayedItems = activeTab === 'active' ? activeItems : cancelledItems;
  const monthlyTotal = calculateMonthlyTotal(subscriptions);
  const nextBillingItem = activeItems[0] ?? null;

  return (
    <div className="min-h-screen bg-bg text-ink">
      <div className="max-w-[640px] mx-auto px-4 py-6 pb-12">
        <header className="flex items-center justify-between pb-6 border-b border-border-subtle">
          <div className="flex items-center gap-2 text-ink">
            <Wallet size={20} strokeWidth={1.8} aria-hidden="true" />
            <span className="font-serif text-h2 text-ink">訂閱管家</span>
          </div>

          {auth && (
            <div className="flex items-center gap-3">
              <span className="text-caption text-ink-secondary">{auth.user.email}</span>
              <button
                type="button"
                onClick={handleLogout}
                className="text-label text-primary hover:underline cursor-pointer"
              >
                登出
              </button>
            </div>
          )}
        </header>

        {!auth ? (
          <main className="py-10">
            <h1 className="font-serif text-h1 text-ink">
              {mode === 'login' ? '歡迎回來，掌握每一筆訂閱。' : '建立你的訂閱管家帳號。'}
            </h1>
            <p className="mt-2 text-body-lg text-ink-secondary">
              登入後即可跨裝置同步訂閱清單與扣款提醒。
            </p>

            <section className="mt-6 bg-surface border border-border rounded-xl p-4 sm:p-6">
              <div role="tablist" className="flex gap-6 border-b border-border-subtle pb-3">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'login'}
                  onClick={() => {
                    setMode('login');
                    setAuthError(null);
                  }}
                  className={`text-label pb-1 cursor-pointer ${
                    mode === 'login'
                      ? 'text-ink border-b-2 border-primary'
                      : 'text-ink-secondary'
                  }`}
                >
                  登入
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'register'}
                  onClick={() => {
                    setMode('register');
                    setAuthError(null);
                  }}
                  className={`text-label pb-1 cursor-pointer ${
                    mode === 'register'
                      ? 'text-ink border-b-2 border-primary'
                      : 'text-ink-secondary'
                  }`}
                >
                  註冊
                </button>
              </div>

              <form onSubmit={handleSubmit} className="mt-4 space-y-4">
                <div>
                  <label htmlFor="email" className="block text-label text-ink mb-2">
                    電子郵件
                  </label>
                  <input
                    id="email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@example.com"
                    className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink placeholder:text-ink-tertiary focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                  />
                </div>

                <div>
                  <label htmlFor="password" className="block text-label text-ink mb-2">
                    密碼
                  </label>
                  <input
                    id="password"
                    type="password"
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="至少 8 碼，含大小寫與數字"
                    className="w-full h-11 px-3 bg-surface border border-border rounded-md text-body text-ink placeholder:text-ink-tertiary focus:outline-none focus:border-border-strong focus:ring-2 focus:ring-primary"
                  />
                </div>

                {authError && (
                  <p role="alert" className="text-caption text-danger">
                    {authError}
                  </p>
                )}

                <div className="flex flex-col sm:flex-row gap-3 pt-2">
                  <button
                    type="submit"
                    disabled={submitting}
                    className="h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
                  >
                    {submitting ? '處理中...' : mode === 'login' ? '登入' : '建立帳號'}
                  </button>

                  <button
                    type="button"
                    onClick={handleDemoLogin}
                    disabled={submitting}
                    className="h-11 px-5 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer disabled:opacity-60"
                  >
                    Demo 帳號一鍵登入
                  </button>
                </div>
              </form>
            </section>
          </main>
        ) : (
          <main className="py-6">
            <section className="space-y-2">
              <p className="text-label text-ink-secondary">本月總花費（月均估算）</p>
              <p className="text-amount-xl text-ink tabular-nums">
                {formatCurrencyTwd(monthlyTotal)}
              </p>
              <p className="text-body-sm text-ink-secondary">
                共 {activeItems.length} 筆使用中訂閱
                {nextBillingItem
                  ? ` · 下一筆 ${nextBillingItem.name}（${
                      nextBillingItem.daysUntilBilling === 0
                        ? '今天'
                        : `${nextBillingItem.daysUntilBilling} 天後`
                    }）`
                  : ''}
              </p>
            </section>

            <div className="mt-6 flex items-center justify-between border-b border-border-subtle">
              <div role="tablist" className="flex gap-6">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'active'}
                  onClick={() => setActiveTab('active')}
                  className={`pb-3 text-label cursor-pointer ${
                    activeTab === 'active'
                      ? 'text-ink border-b-2 border-primary'
                      : 'text-ink-secondary'
                  }`}
                >
                  使用中 ({activeItems.length})
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'cancelled'}
                  onClick={() => setActiveTab('cancelled')}
                  className={`pb-3 text-label cursor-pointer ${
                    activeTab === 'cancelled'
                      ? 'text-ink border-b-2 border-primary'
                      : 'text-ink-secondary'
                  }`}
                >
                  已取消 ({cancelledItems.length})
                </button>
              </div>

              <button
                type="button"
                onClick={() => {
                  setEditingItem(null);
                  setFormError(null);
                  setFormOpen(true);
                }}
                className="inline-flex items-center gap-1 h-11 px-4 mb-2 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer"
              >
                <Plus size={20} strokeWidth={1.8} aria-hidden="true" />
                <span>新增訂閱</span>
              </button>
            </div>

            {subsError && (
              <p role="alert" className="mt-4 text-caption text-danger">
                {subsError}
              </p>
            )}

            {loadingSubs ? (
              <div className="mt-6 space-y-3" aria-label="載入中">
                <div className="h-16 rounded-md bg-surface-subtle" />
                <div className="h-16 rounded-md bg-surface-subtle" />
                <div className="h-16 rounded-md bg-surface-subtle" />
              </div>
            ) : displayedItems.length === 0 ? (
              <div className="py-10 text-center">
                <p className="text-body-lg text-ink-secondary">
                  {activeTab === 'active'
                    ? '這個月你還沒有任何使用中的訂閱紀錄。'
                    : '目前沒有已取消的訂閱。'}
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-border-subtle">
                {displayedItems.map((sub) => {
                  const isDueSoon =
                    sub.status === 'active' && sub.daysUntilBilling >= 0 && sub.daysUntilBilling <= 3;

                  return (
                    <li key={sub.id}>
                      <button
                        type="button"
                        onClick={() => handleOpenDetail(sub)}
                        className="w-full min-h-16 flex items-center justify-between py-3 hover:bg-surface-hover transition-colors duration-150 text-left cursor-pointer"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <BrandBadge name={sub.name} />
                          <div className="min-w-0">
                            <p
                              className={`text-body font-medium truncate ${
                                sub.status === 'cancelled' ? 'text-ink-tertiary' : 'text-ink'
                              }`}
                            >
                              {sub.name}
                            </p>
                            <p className="text-caption text-ink-secondary flex items-center gap-1">
                              {isDueSoon && (
                                <span
                                  aria-hidden="true"
                                  className="inline-block w-1.5 h-1.5 rounded-full bg-warning"
                                />
                              )}
                              <span>
                                {CYCLE_LABEL[sub.cycle]} {sub.billingDay} 號扣款 · {sub.category}
                                {isDueSoon ? ` · ${sub.daysUntilBilling} 天後` : ''}
                              </span>
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          <span
                            className={`text-amount tabular-nums ${
                              sub.status === 'cancelled' ? 'text-ink-tertiary' : 'text-ink'
                            }`}
                          >
                            {formatCurrencyTwd(sub.amount, sub.currency)}
                          </span>
                          <ChevronRight
                            size={20}
                            strokeWidth={1.8}
                            className="text-ink-tertiary"
                            aria-hidden="true"
                          />
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </main>
        )}
      </div>

      {formOpen && (
        <SubscriptionFormModal
          initialItem={editingItem}
          submitting={formSubmitting}
          error={formError}
          onClose={() => {
            setFormOpen(false);
            setEditingItem(null);
          }}
          onSubmit={handleSaveSubscription}
        />
      )}

      {selectedDetail && (
        <SubscriptionDetailModal
          detail={selectedDetail}
          submitting={detailSubmitting}
          onClose={() => setSelectedDetail(null)}
          onEdit={() => {
            setEditingItem(selectedDetail);
            setSelectedDetail(null);
            setFormError(null);
            setFormOpen(true);
          }}
          onCheckIn={handleCheckIn}
          onConfirmCancel={handleConfirmCancel}
          onReactivate={handleReactivate}
        />
      )}

      {toast && (
        <div
          role="status"
          className="fixed bottom-6 left-1/2 -translate-x-1/2 px-4 py-2 rounded-full bg-ink text-ink-inverse text-body-sm shadow-[var(--shadow-pop)]"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
