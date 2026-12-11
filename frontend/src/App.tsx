import { useEffect, useState, type FormEvent } from 'react';
import { ChevronRight, Wallet } from 'lucide-react';
import {
  fetchSubscriptions,
  loadStoredAuth,
  loginDemoAccount,
  loginWithPassword,
  registerAccount,
  saveStoredAuth,
  type AuthResponse,
  type SubscriptionItem,
} from './api/auth';
import { BrandBadge } from './components/BrandBadge';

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

  const authSessionKey = auth ? `${auth.user.id}:${auth.user.email}` : null;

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
    setEmail('');
    setPassword('');
    setAuthError(null);
  }

  return (
    <div className="min-h-screen bg-bg text-ink">
      <div className="max-w-[640px] mx-auto px-4 py-6">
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
          <main className="py-8">
            <h1 className="font-serif text-h1 text-ink">
              已登入，目前共有 {subscriptions.length} 筆訂閱。
            </h1>
            <p className="mt-2 text-body-sm text-ink-secondary">
              帳號：{auth.user.email}
            </p>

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
            ) : (
              <ul className="mt-6 divide-y divide-border-subtle">
                {subscriptions.map((sub) => (
                  <li
                    key={sub.id}
                    className="flex items-center justify-between py-3 hover:bg-surface-hover transition-colors duration-150"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <BrandBadge name={sub.name} />
                      <div className="min-w-0">
                        <p className="text-body font-medium text-ink truncate">{sub.name}</p>
                        <p className="text-caption text-ink-secondary">
                          {CYCLE_LABEL[sub.cycle]} {sub.billingDay} 號扣款 · {sub.category}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-amount text-ink tabular-nums">
                        {sub.currency} {sub.amount.toLocaleString('en-US')}
                      </span>
                      <ChevronRight
                        size={20}
                        strokeWidth={1.8}
                        className="text-ink-tertiary"
                        aria-hidden="true"
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </main>
        )}
      </div>
    </div>
  );
}
