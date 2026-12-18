import { useCallback, useEffect, useState, type FormEvent, type MouseEvent } from 'react';
import { Bell, ChartColumn, ChevronRight, House, Mail, Plus, Search, Settings, Wallet } from 'lucide-react';
import {
  AuthExpiredError,
  clearAuthSession,
  fetchSubscriptions,
  isJwtExpired,
  loadStoredAuth,
  loginDemoAccount,
  loginWithPassword,
  refreshSessionSingleFlight,
  registerAccount,
  saveStoredAuth,
  type AuthResponse,
  type SubscriptionDetail,
  type SubscriptionItem,
  type SubscriptionSummary,
} from './api/auth';
import {
  cancelSubscription,
  checkInSubscription,
  createSubscription,
  exportSubscriptions,
  fetchReminders,
  fetchSubscriptionDetail,
  fetchSubscriptionSummary,
  importSubscriptions,
  reactivateSubscription,
  updateSubscription,
  type ExportedSubscription,
  type ReminderItem,
  type SaveSubscriptionInput,
} from './api/subscriptions';
import {
  confirmReceipt,
  createSampleReceipt,
  dismissReceipt,
  fetchPendingReceipts,
  type ConfirmReceiptOptions,
  type ParsedReceipt,
} from './api/receipts';
import {
  completeGmailOAuth,
  disconnectGmail,
  fetchGmailStatus,
  startGmailOAuth,
  type GmailStatus,
} from './api/gmail';
import { AnalyticsView } from './components/AnalyticsView';
import { BottomQuickAddBar } from './components/BottomQuickAddBar';
import { BrandBadge } from './components/BrandBadge';
import { ReceiptsModal } from './components/ReceiptsModal';
import { SearchCommandModal } from './components/SearchCommandModal';
import { SettingsModal } from './components/SettingsModal';
import { SubscriptionDetailModal } from './components/SubscriptionDetailModal';
import { SubscriptionFormModal } from './components/SubscriptionFormModal';
import { SUBSCRIPTION_CATEGORIES } from './data/presetServices';
import { formatCurrencyTwd } from './utils/format';
import { parseQuickAddText, type QuickAddDraft } from './utils/quickAddParser';

const CYCLE_LABEL: Record<SubscriptionItem['cycle'], string> = {
  monthly: '每月',
  quarterly: '每季',
  yearly: '每年',
};

const CATEGORY_CHIPS = ['全部', ...SUBSCRIPTION_CATEGORIES] as const;

export default function App() {
  const [auth, setAuth] = useState<AuthResponse | null>(() => loadStoredAuth());
  const [sessionVerified, setSessionVerified] = useState<boolean>(() => !loadStoredAuth());
  const [sessionVerifyError, setSessionVerifyError] = useState<string | null>(null);
  const [verifyAttempt, setVerifyAttempt] = useState(0);
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [subscriptions, setSubscriptions] = useState<SubscriptionItem[]>([]);
  const [summary, setSummary] = useState<SubscriptionSummary>({
    monthlyTotal: 0,
    activeCount: 0,
    nextBilling: null,
    categoryTotals: [],
    monthlySeries: [],
    hasMixedCycles: false,
    monthOverMonthDelta: null,
  });
  const [route, setRoute] = useState<'/' | '/analytics'>(() =>
    window.location.pathname === '/analytics' ? '/analytics' : '/'
  );
  const [loadingSubs, setLoadingSubs] = useState(false);
  const [subsError, setSubsError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'active' | 'cancelled'>('active');
  const [selectedCategory, setSelectedCategory] = useState<string>('全部');

  const [formOpen, setFormOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<SubscriptionItem | SubscriptionDetail | null>(null);
  const [quickDraft, setQuickDraft] = useState<QuickAddDraft | null>(null);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [searchOpen, setSearchOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsSubmitting, setSettingsSubmitting] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [pendingReceipts, setPendingReceipts] = useState<ParsedReceipt[]>([]);
  const [receiptsError, setReceiptsError] = useState<string | null>(null);
  const [receiptsOpen, setReceiptsOpen] = useState(false);
  const [receiptSubmittingId, setReceiptSubmittingId] = useState<string | null>(null);
  const [gmailStatus, setGmailStatus] = useState<GmailStatus | null>(null);
  const [gmailSubmitting, setGmailSubmitting] = useState(false);
  const [gmailError, setGmailError] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<SubscriptionDetail | null>(null);
  const [detailSubmitting, setDetailSubmitting] = useState(false);
  const [contextMenu, setContextMenu] = useState<{
    item: SubscriptionItem;
    x: number;
    y: number;
  } | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const authSessionKey = auth ? `${auth.user.id}:${auth.user.email}` : null;

  const reloadDashboard = useCallback(async (currentAuth: AuthResponse) => {
    const latestAuth = loadStoredAuth() ?? currentAuth;
    const [items, nextSummary, nextReminders] = await Promise.all([
      fetchSubscriptions(latestAuth, setAuth),
      fetchSubscriptionSummary(latestAuth, setAuth),
      fetchReminders(latestAuth, setAuth),
    ]);
    setSubscriptions(items);
    setSummary(nextSummary);
    setReminders(nextReminders);

    try {
      const nextReceipts = await fetchPendingReceipts(loadStoredAuth() ?? latestAuth, setAuth);
      setPendingReceipts(nextReceipts);
      setReceiptsError(null);
    } catch {
      setReceiptsError('無法載入待確認收據。');
    }

    try {
      const nextGmail = await fetchGmailStatus(loadStoredAuth() ?? latestAuth, setAuth);
      setGmailStatus(nextGmail);
    } catch {
      // Keep dashboard core numbers unaffected if Gmail status fails
    }
  }, []);

  useEffect(() => {
    function handlePopState() {
      setRoute(window.location.pathname === '/analytics' ? '/analytics' : '/');
    }
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  function navigateTo(nextRoute: '/' | '/analytics') {
    if (window.location.pathname !== nextRoute) {
      window.history.pushState(null, '', nextRoute);
    }
    setRoute(nextRoute);
  }

  useEffect(() => {
    if (!authSessionKey) {
      setSubscriptions([]);
      setReminders([]);
      setPendingReceipts([]);
      setGmailStatus(null);
      setGmailError(null);
      setSessionVerified(false);
      setSessionVerifyError(null);
      setSummary({
        monthlyTotal: 0,
        activeCount: 0,
        nextBilling: null,
        categoryTotals: [],
        monthlySeries: [],
        hasMixedCycles: false,
        monthOverMonthDelta: null,
      });
      return;
    }

    const initialAuth = loadStoredAuth() ?? auth;
    if (!initialAuth) {
      setSubscriptions([]);
      setReminders([]);
      setPendingReceipts([]);
      setSessionVerified(false);
      return;
    }

    let cancelled = false;
    setLoadingSubs(true);
    setSubsError(null);
    setReceiptsError(null);
    setSessionVerifyError(null);

    const updateAuthIfActive = (nextAuth: AuthResponse | null) => {
      if (!cancelled) {
        setAuth(nextAuth);
      }
    };

    async function runInitialLoad(startAuth: AuthResponse) {
      let activeAuth: AuthResponse = startAuth;
      if (isJwtExpired(activeAuth.accessToken)) {
        try {
          activeAuth = await refreshSessionSingleFlight(activeAuth.refreshToken, updateAuthIfActive);
        } catch (err: unknown) {
          if (cancelled) return;
          if (err instanceof AuthExpiredError) {
            clearAuthSession();
            setAuth(null);
            return;
          }
          const msg =
            err instanceof TypeError || (err instanceof Error && /failed to fetch/i.test(err.message))
              ? '無法連線至伺服器，請稍後重試。'
              : err instanceof Error
                ? err.message
                : '無法連線至伺服器，請稍後重試。';
          setSessionVerifyError(msg);
          setLoadingSubs(false);
          return;
        }
      }

      if (cancelled) return;

      void fetchPendingReceipts(activeAuth, updateAuthIfActive)
        .then((nextReceipts) => {
          if (!cancelled) {
            setPendingReceipts(nextReceipts);
          }
        })
        .catch(() => {
          if (!cancelled) {
            setReceiptsError('無法載入待確認收據。');
          }
        });

      void fetchGmailStatus(activeAuth, updateAuthIfActive)
        .then((nextGmail) => {
          if (!cancelled) {
            setGmailStatus(nextGmail);
          }
        })
        .catch(() => {
          // Keep dashboard unaffected if Gmail status fails
        });

      try {
        const [items, nextSummary, nextReminders] = await Promise.all([
          fetchSubscriptions(activeAuth, updateAuthIfActive),
          fetchSubscriptionSummary(activeAuth, updateAuthIfActive),
          fetchReminders(activeAuth, updateAuthIfActive),
        ]);
        if (!cancelled) {
          setSubscriptions(items);
          setSummary(nextSummary);
          setReminders(nextReminders);
          setSessionVerified(true);
        }
      } catch (err: unknown) {
        if (cancelled) return;
        if (!loadStoredAuth()) {
          setAuth(null);
          return;
        }
        const msg = err instanceof Error ? err.message : '載入失敗';
        if (!sessionVerified) {
          setSessionVerifyError(msg);
        } else {
          setSubsError(msg);
        }
      } finally {
        if (!cancelled) {
          setLoadingSubs(false);
        }
      }
    }

    void runInitialLoad(initialAuth);

    return () => {
      cancelled = true;
    };
    // authSessionKey and verifyAttempt intentionally scope fetches to login/logout/retry transitions; token refresh updates state without re-fetching.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authSessionKey, verifyAttempt]);

  useEffect(() => {
    if (!auth || !sessionVerified) return;

    function handleKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      const isTyping =
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT';

      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setSearchOpen(true);
        return;
      }

      if (event.key === 'Escape') {
        setSearchOpen(false);
        setContextMenu(null);
        setSelectedDetail(null);
        setFormOpen(false);
        return;
      }

      if (isTyping) return;

      if (event.key === '/') {
        event.preventDefault();
        setSearchOpen(true);
      } else if (event.key.toLowerCase() === 'n') {
        event.preventDefault();
        setEditingItem(null);
        setQuickDraft(null);
        setFormError(null);
        setFormOpen(true);
      }
    }

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [auth, sessionVerified]);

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
      setSessionVerified(true);
      setSessionVerifyError(null);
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
      setSessionVerified(true);
      setSessionVerifyError(null);
      setAuth(nextAuth);
    } catch (err: unknown) {
      setAuthError(err instanceof Error ? err.message : 'Demo 登入失敗');
    } finally {
      setSubmitting(false);
    }
  }

  function handleLogout() {
    clearAuthSession();
    setSessionVerified(false);
    setSessionVerifyError(null);
    setAuth(null);
    setSubscriptions([]);
    setReminders([]);
    setSummary({
      monthlyTotal: 0,
      activeCount: 0,
      nextBilling: null,
      categoryTotals: [],
      monthlySeries: [],
      hasMixedCycles: false,
      monthOverMonthDelta: null,
    });
    setSelectedDetail(null);
    setFormOpen(false);
    setSearchOpen(false);
    setSettingsOpen(false);
    setContextMenu(null);
    setEmail('');
    setPassword('');
    setAuthError(null);
  }

  async function handleExportJson() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setSettingsSubmitting(true);
    setSettingsError(null);
    try {
      const payload = await exportSubscriptions(currentAuth, setAuth);
      const blob = new Blob([JSON.stringify(payload, null, 2)], {
        type: 'application/json',
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `subscriptions-backup-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
      showToast('已匯出 JSON 備份');
    } catch (err: unknown) {
      setSettingsError(err instanceof Error ? err.message : '匯出失敗');
    } finally {
      setSettingsSubmitting(false);
    }
  }

  async function handleImportJson(items: ExportedSubscription[]) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setSettingsSubmitting(true);
    setSettingsError(null);
    try {
      const result = await importSubscriptions(items, currentAuth, setAuth);
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      setSettingsOpen(false);
      showToast(`已匯入 ${result.importedCount} 筆訂閱（略過 ${result.skippedCount} 筆重複）`);
    } catch (err: unknown) {
      setSettingsError(err instanceof Error ? err.message : '匯入失敗');
    } finally {
      setSettingsSubmitting(false);
    }
  }

  async function handleCreateSampleReceipt() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setSettingsSubmitting(true);
    setSettingsError(null);
    try {
      await createSampleReceipt(currentAuth, setAuth);
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      setSettingsOpen(false);
      showToast('已產生一筆測試待確認收據');
    } catch (err: unknown) {
      setSettingsError(err instanceof Error ? err.message : '建立測試收據失敗');
    } finally {
      setSettingsSubmitting(false);
    }
  }

  async function handleConfirmReceipt(id: string, options: ConfirmReceiptOptions) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setReceiptSubmittingId(id);
    try {
      const result = await confirmReceipt(id, options, currentAuth, setAuth);
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      showToast(
        result.mergedWithExisting
          ? `已確認「${result.subscription.name}」並更新既有訂閱`
          : `已確認「${result.subscription.name}」並寫入訂閱清單`
      );
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : '確認失敗');
    } finally {
      setReceiptSubmittingId(null);
    }
  }

  async function handleDismissReceipt(id: string) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setReceiptSubmittingId(id);
    try {
      await dismissReceipt(id, currentAuth, setAuth);
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      showToast('已忽略該筆收據');
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : '忽略失敗');
    } finally {
      setReceiptSubmittingId(null);
    }
  }

  async function handleOpenDetailById(id: string) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    try {
      const detail = await fetchSubscriptionDetail(id, currentAuth, setAuth);
      setSelectedDetail(detail);
    } catch (err: unknown) {
      showToast(err instanceof Error ? err.message : '無法讀取詳細資料');
    }
  }

  async function handleOpenEditById(id: string) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    try {
      const detail = await fetchSubscriptionDetail(id, currentAuth, setAuth);
      setEditingItem(detail);
      setQuickDraft(null);
      setFormError(null);
      setFormOpen(true);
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
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      setFormOpen(false);
      setEditingItem(null);
      setQuickDraft(null);
    } catch (err: unknown) {
      setFormError(err instanceof Error ? err.message : '儲存失敗');
    } finally {
      setFormSubmitting(false);
    }
  }

  async function handleCheckInById(id: string) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setDetailSubmitting(true);
    try {
      const updated = await checkInSubscription(id, currentAuth, setAuth);
      if (selectedDetail?.id === id) {
        setSelectedDetail(updated);
      }
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      showToast('已記錄今天有使用');
    } finally {
      setDetailSubmitting(false);
    }
  }

  async function handleCancelById(id: string) {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setDetailSubmitting(true);
    try {
      await cancelSubscription(id, currentAuth, setAuth);
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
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
      await reloadDashboard(loadStoredAuth() ?? currentAuth);
      setSelectedDetail(null);
      setActiveTab('active');
      showToast('已重新啟用訂閱');
    } finally {
      setDetailSubmitting(false);
    }
  }

  function handleQuickAdd(text: string) {
    const draft = parseQuickAddText(text);
    setEditingItem(null);
    setQuickDraft(draft);
    setFormError(null);
    setFormOpen(true);
  }

  useEffect(() => {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth || window.location.pathname !== '/auth/gmail/callback') {
      return;
    }
    if (currentAuth.user.email.trim().toLowerCase() === 'demo@subman.app') {
      window.history.replaceState(null, '', '/');
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const oauthError = params.get('error');
    if (oauthError) {
      window.history.replaceState(null, '', '/');
      setGmailError(
        oauthError === 'access_denied'
          ? '已取消 Gmail 授權，若要自動掃描收據請重新連結。'
          : 'Gmail 授權失敗，請重新連結。'
      );
      setSettingsOpen(true);
      return;
    }

    const code = params.get('code');
    const state = params.get('state');
    if (!code || !state) {
      return;
    }

    const redirectUri = `${window.location.origin}/auth/gmail/callback`;
    window.history.replaceState(null, '', '/');
    setGmailSubmitting(true);
    setGmailError(null);
    void completeGmailOAuth(code, state, redirectUri, currentAuth, setAuth)
      .then((nextStatus) => {
        setGmailStatus(nextStatus);
        showToast('Gmail 已連結');
      })
      .catch((err) => {
        setGmailError(err instanceof Error ? err.message : 'Gmail 授權失敗。');
        setSettingsOpen(true);
      })
      .finally(() => {
        setGmailSubmitting(false);
      });
  }, [authSessionKey]);

  async function handleConnectGmail() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setGmailSubmitting(true);
    setGmailError(null);
    try {
      const redirectUri = `${window.location.origin}/auth/gmail/callback`;
      const authorizationUrl = await startGmailOAuth(redirectUri, currentAuth, setAuth);
      window.location.assign(authorizationUrl);
    } catch (err) {
      setGmailError(err instanceof Error ? err.message : '無法啟動 Gmail 授權。');
      setGmailSubmitting(false);
    }
  }

  async function handleDisconnectGmail() {
    const currentAuth = loadStoredAuth() ?? auth;
    if (!currentAuth) return;

    setGmailSubmitting(true);
    setGmailError(null);
    try {
      const nextStatus = await disconnectGmail(currentAuth, setAuth);
      setGmailStatus(nextStatus);
      showToast('已解除 Gmail 連結');
    } catch (err) {
      setGmailError(err instanceof Error ? err.message : '解除 Gmail 連結失敗。');
    } finally {
      setGmailSubmitting(false);
    }
  }

  function handleRowContextMenu(event: MouseEvent, item: SubscriptionItem) {
    event.preventDefault();
    setContextMenu({
      item,
      x: event.clientX,
      y: event.clientY,
    });
  }

  const activeItems = subscriptions.filter((s) => s.status === 'active');
  const cancelledItems = subscriptions.filter((s) => s.status === 'cancelled');
  const tabItems = activeTab === 'active' ? activeItems : cancelledItems;
  const displayedItems =
    selectedCategory === '全部'
      ? tabItems
      : tabItems.filter((item) => item.category === selectedCategory);

  const nextBilling = summary.nextBilling;
  const headline =
    summary.activeCount === 0
      ? '這個月你還沒有任何訂閱紀錄。'
      : nextBilling && nextBilling.daysUntilBilling <= 3
        ? `留意一下，${nextBilling.name} 即將扣款。`
        : '早安，今天沒有要扣款的訂閱。';

  return (
    <div
      className="min-h-screen bg-bg text-ink"
      onClick={() => {
        if (contextMenu) setContextMenu(null);
      }}
    >
      <div className="max-w-[640px] mx-auto px-4 py-4 pb-24">
        <header className="pb-3 border-b border-border-subtle space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-ink">
              <Wallet size={20} strokeWidth={1.8} aria-hidden="true" />
              <span className="font-serif text-h2 text-ink">訂閱管家</span>
            </div>

            {auth && sessionVerified && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSearchOpen(true)}
                  aria-label="搜尋訂閱"
                  className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
                >
                  <Search size={20} strokeWidth={1.8} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSettingsError(null);
                    setSettingsOpen(true);
                  }}
                  aria-label="設定"
                  className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
                >
                  <Settings size={20} strokeWidth={1.8} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="h-11 px-3 text-label text-primary hover:underline cursor-pointer"
                >
                  登出
                </button>
              </div>
            )}
          </div>

          {auth && sessionVerified && (
            <nav aria-label="主導覽" className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => navigateTo('/')}
                className={`inline-flex items-center gap-1.5 h-11 px-4 rounded-full text-label cursor-pointer ${
                  route === '/'
                    ? 'bg-surface-subtle text-ink'
                    : 'text-ink-secondary hover:bg-surface-hover'
                }`}
              >
                <House size={20} strokeWidth={1.8} aria-hidden="true" />
                <span>總覽</span>
              </button>
              <button
                type="button"
                onClick={() => navigateTo('/analytics')}
                className={`inline-flex items-center gap-1.5 h-11 px-4 rounded-full text-label cursor-pointer ${
                  route === '/analytics'
                    ? 'bg-surface-subtle text-ink'
                    : 'text-ink-secondary hover:bg-surface-hover'
                }`}
              >
                <ChartColumn size={20} strokeWidth={1.8} aria-hidden="true" />
                <span>支出分析</span>
              </button>
            </nav>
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
        ) : !sessionVerified ? (
          <main className="py-12">
            <section className="bg-surface border border-border rounded-xl p-6 text-center space-y-4">
              {sessionVerifyError ? (
                <>
                  <p role="alert" className="text-body text-danger">
                    {sessionVerifyError}
                  </p>
                  <div className="flex items-center justify-center gap-3">
                    <button
                      type="button"
                      onClick={() => setVerifyAttempt((count) => count + 1)}
                      className="h-11 px-5 rounded-full bg-primary text-ink-inverse text-label hover:bg-primary-hover cursor-pointer"
                    >
                      重試
                    </button>
                    <button
                      type="button"
                      onClick={handleLogout}
                      className="h-11 px-5 rounded-full bg-surface border border-border text-ink text-label hover:bg-surface-hover cursor-pointer"
                    >
                      重新登入
                    </button>
                  </div>
                </>
              ) : (
                <p className="text-body text-ink-secondary">正在驗證登入狀態…</p>
              )}
            </section>
          </main>
        ) : route === '/analytics' ? (
          <main className="pt-2">
            <AnalyticsView
              summary={summary}
              loading={loadingSubs}
              onAddClick={() => {
                setEditingItem(null);
                setQuickDraft(null);
                setFormError(null);
                setFormOpen(true);
              }}
            />
          </main>
        ) : (
          <main className="pt-4">
            <section className="space-y-3">
              <h1 className="font-serif text-h2 text-ink">{headline}</h1>

              <div>
                <p className="text-amount-xl text-ink tabular-nums">
                  {formatCurrencyTwd(summary.monthlyTotal)}
                </p>
                <p className="mt-1 text-body-sm text-ink-secondary">
                  本月總額（月均） · 共 {summary.activeCount} 筆使用中訂閱
                </p>
              </div>

              {nextBilling && (
                <button
                  type="button"
                  onClick={() => handleOpenDetailById(nextBilling.id)}
                  className="w-full flex items-center justify-between p-4 rounded-xl bg-inverse hover:bg-inverse-hover text-ink-inverse text-left transition-colors duration-150 cursor-pointer"
                >
                  <div>
                    <p className="text-caption text-ink-inverse-secondary">下一筆扣款</p>
                    <p className="text-h3 text-ink-inverse">
                      {nextBilling.name} ·{' '}
                      {nextBilling.daysUntilBilling === 0
                        ? '今天扣款'
                        : `${nextBilling.daysUntilBilling} 天後`}
                    </p>
                  </div>
                  <span className="text-amount-lg text-ink-inverse tabular-nums">
                    {formatCurrencyTwd(nextBilling.amount, nextBilling.currency)}
                  </span>
                </button>
              )}

              {receiptsError && (
                <div
                  role="alert"
                  className="p-4 rounded-xl bg-danger-bg border border-border text-body-sm text-danger"
                >
                  {receiptsError}
                </div>
              )}

              {pendingReceipts.length > 0 && (
                <div
                  aria-label="待確認收據卡"
                  className="p-4 rounded-xl bg-surface border border-border flex items-center justify-between gap-3"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <Mail
                      size={20}
                      strokeWidth={1.8}
                      className="text-warning shrink-0 mt-0.5"
                      aria-hidden="true"
                    />
                    <div className="min-w-0">
                      <p className="text-h3 text-ink">
                        有 {pendingReceipts.length} 封待確認收據
                      </p>
                      <p className="text-body-sm text-ink-secondary">
                        偵測到新的扣款收據，確認後才會寫入正式訂閱清單。
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setReceiptsOpen(true)}
                    className="h-11 px-4 shrink-0 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer"
                  >
                    去確認
                  </button>
                </div>
              )}

              {reminders.length > 0 && (
                <div
                  aria-label="扣款提醒"
                  className="p-4 rounded-xl bg-warning-bg border border-border space-y-2"
                >
                  <div className="flex items-center gap-2 text-warning">
                    <Bell size={20} strokeWidth={1.8} aria-hidden="true" />
                    <span className="text-label text-ink">
                      即將扣款提醒（{reminders.length} 筆）
                    </span>
                  </div>
                  <ul className="space-y-1">
                    {reminders.map((r) => (
                      <li key={r.id}>
                        <button
                          type="button"
                          onClick={() => handleOpenDetailById(r.id)}
                          className="w-full flex items-center justify-between text-body-sm text-ink hover:underline text-left cursor-pointer"
                        >
                          <span>
                            {r.name} ·{' '}
                            {r.daysUntilBilling === 0 ? '今天扣款' : `${r.daysUntilBilling} 天後`}
                          </span>
                          <span className="tabular-nums font-medium">
                            {formatCurrencyTwd(r.amount, r.currency)}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>

            <div className="mt-5 flex items-center gap-2 overflow-x-auto pb-1">
              {CATEGORY_CHIPS.map((cat) => {
                const selected = selectedCategory === cat;
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setSelectedCategory(cat)}
                    className={`h-9 px-4 rounded-full text-label whitespace-nowrap cursor-pointer transition-colors duration-150 ${
                      selected
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-surface-subtle text-ink hover:bg-surface-hover'
                    }`}
                  >
                    {cat}
                  </button>
                );
              })}
            </div>

            <div className="mt-4 flex items-center justify-between border-b border-border-subtle">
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
                  setQuickDraft(null);
                  setFormError(null);
                  setFormOpen(true);
                }}
                className="inline-flex items-center gap-1 h-11 px-4 mb-2 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer"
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
                    ? '目前沒有符合條件的訂閱紀錄。'
                    : '目前沒有已取消的訂閱。'}
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-border-subtle">
                {displayedItems.map((sub) => {
                  const isDueSoon =
                    sub.status === 'active' &&
                    sub.daysUntilBilling >= 0 &&
                    sub.daysUntilBilling <= 3;

                  return (
                    <li key={sub.id} onContextMenu={(e) => handleRowContextMenu(e, sub)}>
                      <button
                        type="button"
                        onClick={() => handleOpenDetailById(sub.id)}
                        className="w-full min-h-16 flex items-center justify-between py-3 hover:bg-surface-hover transition-colors duration-150 text-left cursor-pointer"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <BrandBadge name={sub.name} color={sub.color} />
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

      {auth && sessionVerified && route === '/' && <BottomQuickAddBar onQuickAdd={handleQuickAdd} />}

      {contextMenu && (
        <div
          role="menu"
          style={{ top: contextMenu.y, left: contextMenu.x }}
          className="fixed z-50 w-44 bg-surface border border-border rounded-lg shadow-pop py-1"
        >
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              const id = contextMenu.item.id;
              setContextMenu(null);
              void handleOpenEditById(id);
            }}
            className="w-full h-10 px-4 text-left text-body-sm text-ink hover:bg-surface-hover cursor-pointer"
          >
            編輯
          </button>
          {contextMenu.item.status === 'active' && (
            <>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  const id = contextMenu.item.id;
                  setContextMenu(null);
                  void handleCheckInById(id);
                }}
                className="w-full h-10 px-4 text-left text-body-sm text-ink hover:bg-surface-hover cursor-pointer"
              >
                今天有使用
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  const id = contextMenu.item.id;
                  setContextMenu(null);
                  void handleCancelById(id);
                }}
                className="w-full h-10 px-4 text-left text-body-sm text-danger hover:bg-surface-hover cursor-pointer"
              >
                取消訂閱
              </button>
            </>
          )}
        </div>
      )}

      {searchOpen && (
        <SearchCommandModal
          subscriptions={activeItems}
          onClose={() => setSearchOpen(false)}
          onSelect={(item) => {
            void handleOpenDetailById(item.id);
          }}
        />
      )}

      {settingsOpen && (
        <SettingsModal
          submitting={settingsSubmitting}
          error={settingsError}
          gmailStatus={gmailStatus}
          gmailSubmitting={gmailSubmitting}
          gmailError={gmailError}
          onClose={() => {
            setSettingsOpen(false);
            setGmailError(null);
          }}
          onExport={handleExportJson}
          onImport={handleImportJson}
          onCreateSampleReceipt={handleCreateSampleReceipt}
          onConnectGmail={handleConnectGmail}
          onDisconnectGmail={handleDisconnectGmail}
        />
      )}

      {receiptsOpen && (
        <ReceiptsModal
          receipts={pendingReceipts}
          submittingId={receiptSubmittingId}
          onClose={() => setReceiptsOpen(false)}
          onConfirm={handleConfirmReceipt}
          onDismiss={handleDismissReceipt}
        />
      )}

      {formOpen && (
        <SubscriptionFormModal
          initialItem={editingItem}
          draft={quickDraft}
          submitting={formSubmitting}
          error={formError}
          onClose={() => {
            setFormOpen(false);
            setEditingItem(null);
            setQuickDraft(null);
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
            setQuickDraft(null);
            setSelectedDetail(null);
            setFormError(null);
            setFormOpen(true);
          }}
          onCheckIn={() => handleCheckInById(selectedDetail.id)}
          onConfirmCancel={() => handleCancelById(selectedDetail.id)}
          onReactivate={handleReactivate}
        />
      )}

      {toast && (
        <div
          role="status"
          className="fixed bottom-20 left-1/2 -translate-x-1/2 z-40 px-4 py-2 rounded-full bg-ink text-ink-inverse text-body-sm shadow-pop"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
