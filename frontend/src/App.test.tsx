import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import App from './App';
import type { SubscriptionItem, SubscriptionSummary } from './api/auth';

const API_BASE = 'http://localhost:5000';

const INITIAL_SUBSCRIPTIONS: SubscriptionItem[] = [
  {
    id: '1',
    name: 'Netflix',
    amount: 390,
    currency: 'TWD',
    cycle: 'monthly',
    billingDay: 15,
    billingMonth: null,
    category: '影音',
    status: 'active',
    remindBeforeDays: 3,
    startDate: '2026-06-01',
    lastUsedDate: null,
    monthlyAverage: 390,
    nextBillingDate: '2026-12-15',
    daysUntilBilling: 4,
    yearlySavings: 4680,
  },
  {
    id: '2',
    name: 'Spotify',
    amount: 149,
    currency: 'TWD',
    cycle: 'monthly',
    billingDay: 20,
    billingMonth: null,
    category: '音樂',
    status: 'active',
    remindBeforeDays: 3,
    startDate: '2026-02-01',
    lastUsedDate: null,
    monthlyAverage: 149,
    nextBillingDate: '2026-12-20',
    daysUntilBilling: 9,
    yearlySavings: 1788,
  },
  {
    id: '3',
    name: 'YouTube',
    amount: 199,
    currency: 'TWD',
    cycle: 'monthly',
    billingDay: 25,
    billingMonth: null,
    category: '影音',
    status: 'active',
    remindBeforeDays: 3,
    startDate: '2026-04-01',
    lastUsedDate: null,
    monthlyAverage: 199,
    nextBillingDate: '2026-12-25',
    daysUntilBilling: 14,
    yearlySavings: 2388,
  },
  {
    id: '4',
    name: 'iCloud+',
    amount: 300,
    currency: 'TWD',
    cycle: 'yearly',
    billingDay: 10,
    billingMonth: 6,
    category: '雲端',
    status: 'active',
    remindBeforeDays: 3,
    startDate: '2025-10-01',
    lastUsedDate: null,
    monthlyAverage: 25,
    nextBillingDate: '2027-06-10',
    daysUntilBilling: 181,
    yearlySavings: 300,
  },
  {
    id: '5',
    name: 'ChatGPT',
    amount: 650,
    currency: 'TWD',
    cycle: 'monthly',
    billingDay: 5,
    billingMonth: null,
    category: '工具',
    status: 'active',
    remindBeforeDays: 3,
    startDate: '2026-08-01',
    lastUsedDate: null,
    monthlyAverage: 650,
    nextBillingDate: '2027-01-05',
    daysUntilBilling: 25,
    yearlySavings: 7800,
  },
];

let dbItems: SubscriptionItem[] = [];
let notesMap: Record<string, string | null> = {};
let receiptItems: Array<{
  id: string;
  provider: string;
  itemName: string;
  amount: number;
  currency: string;
  billingDate: string;
  nextBillingDate: string | null;
  gmailMessageId: string;
  rawSnippet: string;
  cycle: 'monthly' | 'quarterly' | 'yearly';
  category: string;
  status: 'pending' | 'confirmed' | 'dismissed';
  createdAt: string;
  matchedSubscriptionId?: string | null;
  matchedExistingAmount?: number | null;
  matchedDifferentCurrency?: string | null;
}> = [];

function buildSummary(): SubscriptionSummary {
  const active = dbItems.filter((s) => s.status === 'active');
  const monthlyTotal = active.reduce((sum, s) => sum + s.monthlyAverage, 0);
  const first = active[0] ?? null;

  const grouped = new Map<string, number>();
  for (const item of active) {
    grouped.set(item.category, (grouped.get(item.category) ?? 0) + item.monthlyAverage);
  }
  const categoryTotals = Array.from(grouped.entries())
    .map(([category, monthlyAverage]) => ({
      category,
      monthlyAverage,
      percentage: monthlyTotal > 0 ? Math.round((monthlyAverage / monthlyTotal) * 1000) / 10 : 0,
    }))
    .sort((a, b) => b.monthlyAverage - a.monthlyAverage);

  const hasMixedCycles =
    active.length >= 2 && new Set(active.map((s) => s.cycle)).size >= 2;

  return {
    monthlyTotal,
    activeCount: active.length,
    nextBilling: first
      ? {
          id: first.id,
          name: first.name,
          amount: first.amount,
          currency: first.currency,
          nextBillingDate: first.nextBillingDate,
          daysUntilBilling: first.daysUntilBilling,
        }
      : null,
    categoryTotals,
    monthlySeries: active.length > 0 ? [{ month: '2026-12', monthlyAverage: monthlyTotal }] : [],
    hasMixedCycles,
    monthOverMonthDelta: null,
  };
}

const server = setupServer(
  http.post(`${API_BASE}/api/auth/demo`, () =>
    HttpResponse.json({
      accessToken: 'demo-jwt-token',
      refreshToken: 'demo-refresh-token',
      expiresAt: '2026-12-11T15:30:00Z',
      user: { id: 'u1', email: 'demo@subman.app' },
    })
  ),
  http.post(`${API_BASE}/api/auth/login`, () =>
    HttpResponse.json(
      { message: '帳號或密碼錯誤，請再試一次。' },
      { status: 401 }
    )
  ),
  http.get(`${API_BASE}/api/subscriptions`, () => HttpResponse.json(dbItems)),
  http.get(`${API_BASE}/api/subscriptions/summary`, () => HttpResponse.json(buildSummary())),
  http.get(`${API_BASE}/api/subscriptions/reminders`, () => HttpResponse.json([])),
  http.get(`${API_BASE}/api/receipts`, ({ request }) => {
    const url = new URL(request.url);
    const status = url.searchParams.get('status');
    const filtered = status ? receiptItems.filter((r) => r.status === status) : receiptItems;
    return HttpResponse.json(filtered);
  }),
  http.post(`${API_BASE}/api/receipts/:id/confirm`, ({ params }) => {
    const receipt = receiptItems.find((r) => r.id === params.id);
    if (!receipt) return new HttpResponse(null, { status: 404 });
    receiptItems = receiptItems.map((r) =>
      r.id === params.id ? { ...r, status: 'confirmed' } : r
    );
    const created: SubscriptionItem = {
      id: String(dbItems.length + 1),
      name: receipt.itemName,
      amount: receipt.amount,
      currency: receipt.currency,
      cycle: 'monthly',
      billingDay: 14,
      billingMonth: null,
      category: '音樂',
      status: 'active',
      remindBeforeDays: 3,
      startDate: receipt.billingDate,
      lastUsedDate: null,
      monthlyAverage: receipt.amount,
      nextBillingDate: receipt.nextBillingDate ?? '2027-01-14',
      daysUntilBilling: 30,
      yearlySavings: receipt.amount * 12,
    };
    dbItems = [...dbItems, created];
    return HttpResponse.json({
      receipt: { ...receipt, status: 'confirmed' },
      subscription: created,
      mergedWithExisting: false,
    });
  }),
  http.post(`${API_BASE}/api/receipts/:id/dismiss`, ({ params }) => {
    receiptItems = receiptItems.map((r) =>
      r.id === params.id ? { ...r, status: 'dismissed' } : r
    );
    const updated = receiptItems.find((r) => r.id === params.id);
    return HttpResponse.json(updated);
  }),
  http.get(`${API_BASE}/api/subscriptions/export`, () =>
    HttpResponse.json({
      version: 1,
      exportedAt: '2026-12-14T09:00:00Z',
      subscriptions: dbItems.map((s) => ({
        name: s.name,
        amount: s.amount,
        currency: s.currency,
        cycle: s.cycle,
        billingDay: s.billingDay,
        billingMonth: s.billingMonth,
        category: s.category,
        status: s.status,
        remindBeforeDays: s.remindBeforeDays,
        startDate: s.startDate,
        lastUsedDate: s.lastUsedDate,
        notes: notesMap[s.id] ?? null,
      })),
    })
  ),
  http.post(`${API_BASE}/api/subscriptions/import`, async ({ request }) => {
    const body = (await request.json()) as {
      subscriptions: Array<{
        name: string;
        amount: number;
        currency: string;
        cycle: 'monthly' | 'quarterly' | 'yearly';
        billingDay: number;
        billingMonth: number | null;
        category: string;
        status: 'active' | 'cancelled';
        remindBeforeDays: number;
        startDate: string;
        lastUsedDate: string | null;
        notes: string | null;
      }>;
    };
    let importedCount = 0;
    for (const item of body.subscriptions) {
      const id = String(dbItems.length + 1);
      notesMap[id] = item.notes ?? null;
      dbItems = [
        ...dbItems,
        {
          id,
          name: item.name,
          amount: item.amount,
          currency: item.currency,
          cycle: item.cycle,
          billingDay: item.billingDay,
          billingMonth: item.billingMonth,
          category: item.category,
          status: item.status,
          remindBeforeDays: item.remindBeforeDays,
          startDate: item.startDate,
          lastUsedDate: item.lastUsedDate,
          monthlyAverage: item.amount,
          nextBillingDate: '2026-12-28',
          daysUntilBilling: 14,
          yearlySavings: item.amount * 12,
        },
      ];
      importedCount++;
    }
    return HttpResponse.json({
      importedCount,
      skippedCount: 0,
      totalCount: dbItems.length,
    });
  }),
  http.get(`${API_BASE}/api/subscriptions/:id`, ({ params }) => {
    const item = dbItems.find((s) => s.id === params.id);
    if (!item) return new HttpResponse(null, { status: 404 });
    return HttpResponse.json({
      ...item,
      notes: notesMap[item.id] ?? null,
      estimatedTotalPaid: item.amount * 3,
      daysSinceLastUsed: 2,
    });
  }),
  http.post(`${API_BASE}/api/subscriptions`, async ({ request }) => {
    const body = (await request.json()) as {
      name: string;
      amount: number;
      cycle: 'monthly' | 'quarterly' | 'yearly';
      billingDay: number;
      billingMonth: number | null;
      category: string;
      notes?: string | null;
    };
    const id = String(dbItems.length + 1);
    notesMap[id] = body.notes ?? null;
    const created: SubscriptionItem = {
      id,
      name: body.name,
      amount: body.amount,
      currency: 'TWD',
      cycle: body.cycle,
      billingDay: body.billingDay,
      billingMonth: body.billingMonth,
      category: body.category,
      status: 'active',
      remindBeforeDays: 3,
      startDate: '2026-12-11',
      lastUsedDate: null,
      monthlyAverage: body.amount,
      nextBillingDate: '2026-12-28',
      daysUntilBilling: 17,
      yearlySavings: body.amount * 12,
    };
    dbItems = [...dbItems, created];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.put(`${API_BASE}/api/subscriptions/:id`, async ({ params, request }) => {
    const id = String(params.id);
    const body = (await request.json()) as {
      name: string;
      amount: number;
      cycle: 'monthly' | 'quarterly' | 'yearly';
      billingDay: number;
      billingMonth: number | null;
      category: string;
      notes?: string | null;
    };
    notesMap[id] = body.notes ?? null;
    dbItems = dbItems.map((s) =>
      s.id === id
        ? {
            ...s,
            name: body.name,
            amount: body.amount,
            cycle: body.cycle,
            billingDay: body.billingDay,
            billingMonth: body.billingMonth,
            category: body.category,
          }
        : s
    );
    const updated = dbItems.find((s) => s.id === id);
    return HttpResponse.json(updated);
  }),
  http.post(`${API_BASE}/api/subscriptions/:id/cancel`, ({ params }) => {
    dbItems = dbItems.map((s) =>
      s.id === params.id ? { ...s, status: 'cancelled' } : s
    );
    const updated = dbItems.find((s) => s.id === params.id);
    return HttpResponse.json(updated);
  }),
  http.get(`${API_BASE}/api/gmail/status`, () =>
    HttpResponse.json({
      isDemo: true,
      connected: false,
      status: 'demo_disabled',
      lastScannedAt: null,
      lastErrorCode: null,
    })
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
  dbItems = INITIAL_SUBSCRIPTIONS.map((s) => ({ ...s }));
  notesMap = {};
  receiptItems = [];
});

afterEach(() => {
  server.resetHandlers();
});

afterAll(() => server.close());

describe('App Home Feed, Quick Add, Summary & Auth', () => {
  it('renders backend /summary total, active count, and next billing card after Demo login', async () => {
    render(<App />);

    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    expect(screen.getByText('本月總額（月均） · 共 5 筆使用中訂閱')).toBeInTheDocument();
    expect(screen.getByText('Netflix · 4 天後')).toBeInTheDocument();
    expect(screen.getByText('iCloud+')).toBeInTheDocument();
  });

  it('filters feed by category chip', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '音樂' }));

    expect(screen.getByText('Spotify')).toBeInTheDocument();
    expect(screen.queryByText('ChatGPT')).not.toBeInTheDocument();
  });

  it('parses bottom quick-add input, saves notes, and updates backend /summary total', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('快速新增訂閱'), {
      target: { value: '新增 Disney+ 每月 270，18 號扣' },
    });
    fireEvent.click(screen.getByRole('button', { name: '快速新增' }));

    expect(screen.getByDisplayValue('Disney+')).toBeInTheDocument();
    expect(screen.getByDisplayValue('270')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('備註（選填，最多 200 字）'), {
      target: { value: '家庭共用方案' },
    });
    fireEvent.click(screen.getByRole('button', { name: '儲存' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,683')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Disney+'));
    await waitFor(() => {
      expect(screen.getByText('家庭共用方案')).toBeInTheDocument();
    });
  });

  it('opens search dialog with Ctrl+K', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    expect(screen.getByRole('dialog', { name: '快速搜尋訂閱' })).toBeInTheDocument();
  });

  it('shows monthly and yearly savings when cancelling and updates /summary total', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Netflix'));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '我想取消這個訂閱' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '我想取消這個訂閱' }));
    expect(
      screen.getByText('取消後每個月省 NT$390，一年省 NT$4,680。')
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '我已在官方取消' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,023')).toBeInTheDocument();
    });
    expect(screen.getByRole('tab', { name: '已取消 (1)' })).toBeInTheDocument();
  });

  it('preserves existing notes when editing from feed context menu', async () => {
    notesMap['1'] = '原來的備註內容';
    let capturedPutNotes: string | null | undefined;

    server.use(
      http.put(`${API_BASE}/api/subscriptions/1`, async ({ request }) => {
        const body = (await request.json()) as { notes?: string | null };
        capturedPutNotes = body.notes;
        notesMap['1'] = body.notes ?? null;
        return HttpResponse.json(dbItems[0]);
      })
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    const netflixRow = screen.getByText('Netflix').closest('li');
    expect(netflixRow).not.toBeNull();
    fireEvent.contextMenu(netflixRow!);

    fireEvent.click(screen.getByRole('menuitem', { name: '編輯' }));

    await waitFor(() => {
      expect(screen.getByDisplayValue('原來的備註內容')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '儲存' }));

    await waitFor(() => {
      expect(capturedPutNotes).toBe('原來的備註內容');
    });
  });

  it('refreshes token and retries subscriptions fetch when receiving 401', async () => {
    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: 'expired-token',
        refreshToken: 'valid-refresh-token',
        expiresAt: '2026-12-11T12:00:00Z',
        user: { id: 'u1', email: 'demo@subman.app' },
      })
    );

    server.use(
      http.get(`${API_BASE}/api/subscriptions`, ({ request }) => {
        if (request.headers.get('Authorization') === 'Bearer expired-token') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json(dbItems);
      }),
      http.get(`${API_BASE}/api/subscriptions/summary`, ({ request }) => {
        if (request.headers.get('Authorization') === 'Bearer expired-token') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json(buildSummary());
      }),
      http.get(`${API_BASE}/api/subscriptions/reminders`, ({ request }) => {
        if (request.headers.get('Authorization') === 'Bearer expired-token') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json([]);
      }),
      http.get(`${API_BASE}/api/receipts`, ({ request }) => {
        if (request.headers.get('Authorization') === 'Bearer expired-token') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json([]);
      }),
      http.post(`${API_BASE}/api/auth/refresh`, () =>
        HttpResponse.json({
          accessToken: 'new-access-token',
          refreshToken: 'new-refresh-token',
          expiresAt: '2026-12-11T16:00:00Z',
          user: { id: 'u1', email: 'demo@subman.app' },
        })
      )
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    const updated = JSON.parse(localStorage.getItem('subman_auth') ?? '{}');
    expect(updated.accessToken).toBe('new-access-token');
    expect(updated.refreshToken).toBe('new-refresh-token');
  });

  it('clears stored auth and returns to login screen when refresh fails after 401', async () => {
    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: 'expired-token',
        refreshToken: 'expired-refresh-token',
        expiresAt: '2026-12-11T12:00:00Z',
        user: { id: 'u1', email: 'demo@subman.app' },
      })
    );

    server.use(
      http.get(`${API_BASE}/api/subscriptions`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/subscriptions/summary`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/subscriptions/reminders`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/receipts`, () => new HttpResponse(null, { status: 401 })),
      http.post(`${API_BASE}/api/auth/refresh`, () => new HttpResponse(null, { status: 401 }))
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('歡迎回來，掌握每一筆訂閱。')).toBeInTheDocument();
    });

    expect(localStorage.getItem('subman_auth')).toBeNull();
  });

  it('navigates to /analytics and renders pie + bar charts from backend /summary without home charts', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    expect(screen.queryByLabelText('類別占比圓餅圖')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '支出分析' }));

    expect(window.location.pathname).toBe('/analytics');
    expect(screen.getByLabelText('類別占比圓餅圖')).toBeInTheDocument();
    expect(screen.getByLabelText('每月支出長條圖')).toBeInTheDocument();
    expect(screen.getByText('NT$650（46.0%）')).toBeInTheDocument();
    expect(screen.getByText('NT$589（41.7%）')).toBeInTheDocument();
    expect(screen.getByText('NT$149（10.5%）')).toBeInTheDocument();
    expect(screen.getByText('NT$25（1.8%）')).toBeInTheDocument();
    expect(screen.queryByText(/比上個月/)).not.toBeInTheDocument();
  });

  it('shows number cards without charts when only 1 active subscription exists', async () => {
    dbItems = [INITIAL_SUBSCRIPTIONS[0]];
    window.history.replaceState(null, '', '/analytics');

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('目前只有 1 筆訂閱，新增第 2 筆後就會顯示類別占比圖表。')).toBeInTheDocument();
    });

    expect(screen.queryByLabelText('類別占比圓餅圖')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('每月支出長條圖')).not.toBeInTheDocument();
  });

  it('shows pie chart without bar chart when 2+ subscriptions share the same cycle', async () => {
    dbItems = [INITIAL_SUBSCRIPTIONS[0], INITIAL_SUBSCRIPTIONS[1]];
    window.history.replaceState(null, '', '/analytics');

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByLabelText('類別占比圓餅圖')).toBeInTheDocument();
    });

    expect(screen.queryByLabelText('每月支出長條圖')).not.toBeInTheDocument();
  });

  it('shows empty state without charts when 0 active subscriptions exist', async () => {
    dbItems = [];
    window.history.replaceState(null, '', '/analytics');

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '新增第一筆訂閱' })).toBeInTheDocument();
    });

    expect(screen.queryByLabelText('類別占比圓餅圖')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('每月支出長條圖')).not.toBeInTheDocument();
  });

  it('excludes cancelled subscriptions and updates /analytics after cancelling', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Netflix'));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '我想取消這個訂閱' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: '我想取消這個訂閱' }));
    fireEvent.click(screen.getByRole('button', { name: '我已在官方取消' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,023')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '支出分析' }));

    expect(screen.getByText('NT$1,023')).toBeInTheDocument();
    expect(screen.getByText('NT$199（19.5%）')).toBeInTheDocument();
  });

  it('exports and imports JSON backup from Settings modal', async () => {
    dbItems = [];
    if (!URL.createObjectURL) {
      URL.createObjectURL = () => 'blob:mock';
    }
    if (!URL.revokeObjectURL) {
      URL.revokeObjectURL = () => {};
    }

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$0')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '設定' }));

    const backupFile = new File(
      [
        JSON.stringify({
          version: 1,
          subscriptions: [
            {
              name: 'Netflix',
              amount: 390,
              currency: 'TWD',
              cycle: 'monthly',
              billingDay: 15,
              billingMonth: null,
              category: '影音',
              status: 'active',
              remindBeforeDays: 3,
              startDate: '2026-06-01',
              lastUsedDate: null,
              notes: '還原測試',
            },
          ],
        }),
      ],
      'backup.json',
      { type: 'application/json' }
    );
    Object.defineProperty(backupFile, 'text', {
      value: async () =>
        JSON.stringify({
          version: 1,
          subscriptions: [
            {
              name: 'Netflix',
              amount: 390,
              currency: 'TWD',
              cycle: 'monthly',
              billingDay: 15,
              billingMonth: null,
              category: '影音',
              status: 'active',
              remindBeforeDays: 3,
              startDate: '2026-06-01',
              lastUsedDate: null,
              notes: '還原測試',
            },
          ],
        }),
    });

    fireEvent.change(screen.getByLabelText('匯入 JSON 備份'), {
      target: { files: [backupFile] },
    });

    await waitFor(() => {
      expect(screen.getByText('已匯入 1 筆訂閱（略過 0 筆重複）')).toBeInTheDocument();
    });
    expect(screen.getAllByText('NT$390').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Netflix')).toBeInTheDocument();
  });

  it('displays due-soon reminder banner when reminders exist within 3 days', async () => {
    server.use(
      http.get(`${API_BASE}/api/subscriptions/reminders`, () =>
        HttpResponse.json([
          {
            id: '1',
            name: 'Netflix',
            amount: 390,
            currency: 'TWD',
            nextBillingDate: '2026-12-13',
            daysUntilBilling: 2,
            remindBeforeDays: 3,
          },
        ])
      )
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('即將扣款提醒（1 筆）')).toBeInTheDocument();
    });
    expect(screen.getByText('Netflix · 2 天後')).toBeInTheDocument();
  });

  it('displays pending receipt card and confirms receipt into subscription list', async () => {
    receiptItems = [
      {
        id: 'r1',
        provider: 'spotify',
        itemName: 'Spotify Duo',
        amount: 198,
        currency: 'TWD',
        billingDate: '2026-12-14',
        nextBillingDate: '2027-01-14',
        gmailMessageId: 'msg-1',
        rawSnippet: 'Spotify 扣款收據 NT$198',
        cycle: 'monthly',
        category: '音樂',
        status: 'pending',
        createdAt: '2026-12-14T09:00:00Z',
      },
    ];

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('有 1 封待確認收據')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '去確認' }));
    expect(screen.getByText('Spotify Duo')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '確認寫入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,611')).toBeInTheDocument();
    });
    expect(screen.queryByText('有 1 封待確認收據')).not.toBeInTheDocument();
  });

  it('shows price hike prompt when receipt matches existing active subscription', async () => {
    receiptItems = [
      {
        id: 'r3',
        provider: 'netflix',
        itemName: 'Netflix',
        amount: 490,
        currency: 'TWD',
        billingDate: '2026-12-15',
        nextBillingDate: '2027-01-15',
        gmailMessageId: 'msg-3',
        rawSnippet: 'Netflix 漲價 NT$490',
        cycle: 'monthly',
        category: '影音',
        status: 'pending',
        createdAt: '2026-12-14T09:00:00Z',
        matchedSubscriptionId: '1',
        matchedExistingAmount: 390,
      },
    ];

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('有 1 封待確認收據')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '去確認' }));
    expect(screen.getByText('NT$390 → NT$490，要更新嗎？')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '確認更新' })).toBeInTheDocument();
  });

  it('dismisses pending receipt without changing monthly total', async () => {
    receiptItems = [
      {
        id: 'r2',
        provider: 'netflix',
        itemName: 'Netflix Extra',
        amount: 100,
        currency: 'TWD',
        billingDate: '2026-12-14',
        nextBillingDate: '2027-01-14',
        gmailMessageId: 'msg-2',
        rawSnippet: 'Netflix 扣款收據 NT$100',
        cycle: 'monthly',
        category: '影音',
        status: 'pending',
        createdAt: '2026-12-14T09:00:00Z',
      },
    ];

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('有 1 封待確認收據')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '去確認' }));
    fireEvent.click(screen.getByRole('button', { name: '忽略' }));

    await waitFor(() => {
      expect(screen.queryByText('有 1 封待確認收據')).not.toBeInTheDocument();
    });
    expect(screen.getByText('NT$1,413')).toBeInTheDocument();
  });

  it('keeps home totals and subscriptions visible when /api/receipts fails', async () => {
    server.use(
      http.get(`${API_BASE}/api/receipts`, () => new HttpResponse(null, { status: 500 }))
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    expect(screen.getByText('Netflix')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('無法載入待確認收據。');
  });

  it('does not show arrow price-change text when matched subscription has same amount', async () => {
    receiptItems = [
      {
        id: 'r4',
        provider: 'netflix',
        itemName: 'Netflix',
        amount: 390,
        currency: 'TWD',
        billingDate: '2026-12-15',
        nextBillingDate: '2027-01-15',
        gmailMessageId: 'msg-4',
        rawSnippet: 'Netflix 扣款 NT$390',
        cycle: 'monthly',
        category: '影音',
        status: 'pending',
        createdAt: '2026-12-14T09:00:00Z',
        matchedSubscriptionId: '1',
        matchedExistingAmount: 390,
      },
    ];

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('有 1 封待確認收據')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '去確認' }));
    expect(screen.queryByText(/→/)).not.toBeInTheDocument();
    expect(screen.getByText('已偵測到既有使用中訂閱（NT$390），確認更新扣款日？')).toBeInTheDocument();
  });

  it('closes receipts modal on Escape key and shows currency mismatch notice', async () => {
    receiptItems = [
      {
        id: 'r5',
        provider: 'youtube',
        itemName: 'YouTube',
        amount: 13.99,
        currency: 'USD',
        billingDate: '2026-12-15',
        nextBillingDate: null,
        gmailMessageId: 'msg-5',
        rawSnippet: 'YouTube US$13.99',
        cycle: 'monthly',
        category: '影音',
        status: 'pending',
        createdAt: '2026-12-14T09:00:00Z',
        matchedSubscriptionId: null,
        matchedExistingAmount: null,
        matchedDifferentCurrency: 'TWD',
      },
    ];

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('有 1 封待確認收據')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '去確認' }));
    expect(
      screen.getByText('已偵測到既有 TWD 訂閱，幣別不同不合併，確認後將另開一筆 USD 訂閱。')
    ).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: '待確認收據清單' })).not.toBeInTheDocument();
    });
  });

  it('preserves non-TWD currency when editing a USD subscription', async () => {
    let putBody: Record<string, unknown> | null = null;
    server.use(
      http.get(`${API_BASE}/api/subscriptions`, () =>
        HttpResponse.json([
          ...INITIAL_SUBSCRIPTIONS,
          {
            id: '6',
            name: 'YouTube',
            amount: 13.99,
            currency: 'USD',
            cycle: 'monthly',
            billingDay: 25,
            billingMonth: null,
            category: '影音',
            status: 'active',
            remindBeforeDays: 3,
            startDate: '2026-12-25',
            lastUsedDate: null,
            monthlyAverage: 13.99,
            nextBillingDate: '2026-12-25',
            daysUntilBilling: 14,
            yearlySavings: 167.88,
            notes: null,
          },
        ])
      ),
      http.get(`${API_BASE}/api/subscriptions/6`, () =>
        HttpResponse.json({
          id: '6',
          name: 'YouTube',
          amount: 13.99,
          currency: 'USD',
          cycle: 'monthly',
          billingDay: 25,
          billingMonth: null,
          category: '影音',
          status: 'active',
          remindBeforeDays: 3,
          startDate: '2026-12-25',
          lastUsedDate: null,
          monthlyAverage: 13.99,
          nextBillingDate: '2026-12-25',
          daysUntilBilling: 14,
          yearlySavings: 167.88,
          notes: null,
        })
      ),
      http.put(`${API_BASE}/api/subscriptions/6`, async ({ request }) => {
        putBody = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({
          id: '6',
          name: 'YouTube',
          amount: 13.99,
          currency: 'USD',
          cycle: 'monthly',
          billingDay: 25,
          billingMonth: null,
          category: '影音',
          status: 'active',
          remindBeforeDays: 3,
          startDate: '2026-12-25',
          lastUsedDate: null,
          monthlyAverage: 13.99,
          nextBillingDate: '2026-12-25',
          daysUntilBilling: 14,
          yearlySavings: 167.88,
          notes: null,
        });
      })
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('USD 13.99')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('USD 13.99'));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '編輯' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: '編輯' }));

    await waitFor(() => {
      expect(screen.getByLabelText('金額（USD）')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: '儲存' }));

    await waitFor(() => {
      expect(putBody).not.toBeNull();
    });
    expect(putBody!.currency).toBe('USD');
  });

  it('shows disconnected Gmail state with testing-mode weekly expiry copy and hides entry for Demo account', async () => {
    server.use(
      http.get(`${API_BASE}/api/gmail/status`, () =>
        HttpResponse.json({
          isDemo: false,
          connected: false,
          status: 'disconnected',
          lastScannedAt: null,
          lastErrorCode: null,
        })
      )
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '設定' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '連結 Gmail' })).toBeInTheDocument();
    });
    expect(screen.getByText(/唯讀權限/)).toBeInTheDocument();
    expect(screen.getByText(/35 天/)).toBeInTheDocument();
    expect(screen.getByText(/測試模式/)).toBeInTheDocument();
    expect(screen.getByText(/每週失效/)).toBeInTheDocument();

    // Demo account should not see Gmail connect entry
    server.use(
      http.get(`${API_BASE}/api/gmail/status`, () =>
        HttpResponse.json({
          isDemo: true,
          connected: false,
          status: 'demo_disabled',
          lastScannedAt: null,
          lastErrorCode: null,
        })
      )
    );
    fireEvent.click(screen.getByRole('button', { name: '關閉設定' }));
    fireEvent.click(screen.getByRole('button', { name: '登出' }));
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));
    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: '設定' }));
    await waitFor(() => {
      expect(screen.getByText('資料備份與設定')).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: '連結 Gmail' })).not.toBeInTheDocument();
  });

  it('shows active Gmail state and returns to disconnected after unlink', async () => {
    server.use(
      http.get(`${API_BASE}/api/gmail/status`, () =>
        HttpResponse.json({
          isDemo: false,
          connected: true,
          status: 'active',
          lastScannedAt: '2026-12-15T02:00:00Z',
          lastErrorCode: null,
        })
      ),
      http.delete(`${API_BASE}/api/gmail`, () =>
        HttpResponse.json({
          isDemo: false,
          connected: false,
          status: 'disconnected',
          lastScannedAt: null,
          lastErrorCode: null,
        })
      )
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));
    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '設定' }));
    await waitFor(() => {
      expect(screen.getByText(/上次掃描時間/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '解除連結' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '連結 Gmail' })).toBeInTheDocument();
    });
  });

  it('shows revoked Gmail warning with reconnect action', async () => {
    server.use(
      http.get(`${API_BASE}/api/gmail/status`, () =>
        HttpResponse.json({
          isDemo: false,
          connected: true,
          status: 'revoked',
          lastScannedAt: '2026-12-14T02:00:00Z',
          lastErrorCode: 'invalid_grant',
        })
      )
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));
    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '設定' }));
    await waitFor(() => {
      expect(screen.getByText('Gmail 連結已失效，請重新連結')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: '重新連結 Gmail' })).toBeInTheDocument();
  });

  it('keeps missing_refresh_token error visible after /api/gmail/status resolves', async () => {
    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: 'test-access',
        refreshToken: 'test-refresh',
        expiresAt: '2099-01-01T00:00:00Z',
        user: { id: 'user-1', email: 'normal@example.com' },
      })
    );
    window.history.replaceState(null, '', '/auth/gmail/callback?code=c1&state=s1');

    server.use(
      http.get(`${API_BASE}/api/gmail/status`, async () => {
        await new Promise((resolve) => setTimeout(resolve, 40));
        return HttpResponse.json({
          isDemo: false,
          connected: false,
          status: 'disconnected',
          lastScannedAt: null,
          lastErrorCode: null,
        });
      }),
      http.post(`${API_BASE}/api/gmail/oauth/callback`, () =>
        HttpResponse.json(
          {
            message: '未取得 Gmail refresh token，請重新連結並同意授權。',
            errorCode: 'missing_refresh_token',
          },
          { status: 400 }
        )
      )
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('未取得 Gmail refresh token，請重新連結並同意授權。')).toBeInTheDocument();
    });
    // Wait past status resolution to confirm error was NOT wiped
    await new Promise((resolve) => setTimeout(resolve, 60));
    expect(screen.getByText('未取得 Gmail refresh token，請重新連結並同意授權。')).toBeInTheDocument();
  });

  it('shows denial message and opens SettingsModal when callback receives error=access_denied', async () => {
    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: 'test-access',
        refreshToken: 'test-refresh',
        expiresAt: '2099-01-01T00:00:00Z',
        user: { id: 'user-1', email: 'normal@example.com' },
      })
    );
    window.history.replaceState(null, '', '/auth/gmail/callback?error=access_denied');

    server.use(
      http.get(`${API_BASE}/api/gmail/status`, () =>
        HttpResponse.json({
          isDemo: false,
          connected: false,
          status: 'disconnected',
          lastScannedAt: null,
          lastErrorCode: null,
        })
      )
    );

    render(<App />);

    await waitFor(() => {
      expect(
        screen.getByText('已取消 Gmail 授權，若要自動掃描收據請重新連結。')
      ).toBeInTheDocument();
    });
    expect(window.location.pathname).toBe('/');
  });

  it('clears gmailError on SettingsModal close, preserves callback error if status fails, and ignores callback for Demo account', async () => {
    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: 'test-access',
        refreshToken: 'test-refresh',
        expiresAt: '2099-01-01T00:00:00Z',
        user: { id: 'user-1', email: 'normal@example.com' },
      })
    );
    window.history.replaceState(null, '', '/auth/gmail/callback?code=c1&state=s1');

    server.use(
      http.get(`${API_BASE}/api/gmail/status`, () => new HttpResponse(null, { status: 500 })),
      http.post(`${API_BASE}/api/gmail/oauth/callback`, () =>
        HttpResponse.json(
          { message: 'OAuth state 驗證失敗或已過期，請重新連結 Gmail。' },
          { status: 400 }
        )
      )
    );

    render(<App />);

    await waitFor(() => {
      expect(
        screen.getByText('OAuth state 驗證失敗或已過期，請重新連結 Gmail。')
      ).toBeInTheDocument();
    });

    // Closing SettingsModal clears gmailError
    fireEvent.click(screen.getByRole('button', { name: '關閉設定' }));
    fireEvent.click(screen.getByRole('button', { name: '設定' }));
    await waitFor(() => {
      expect(screen.getByText('資料備份與設定')).toBeInTheDocument();
    });
    expect(
      screen.queryByText('OAuth state 驗證失敗或已過期，請重新連結 Gmail。')
    ).not.toBeInTheDocument();

    // Demo account visiting /auth/gmail/callback does NOT open SettingsModal
    fireEvent.click(screen.getByRole('button', { name: '關閉設定' }));
    fireEvent.click(screen.getByRole('button', { name: '登出' }));
    window.history.replaceState(null, '', '/auth/gmail/callback?error=access_denied');
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });
    expect(window.location.pathname).toBe('/');
    expect(screen.queryByText('資料備份與設定')).not.toBeInTheDocument();
  });

  it('refreshes only once across concurrent and late 401 responses without logging out', async () => {
    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: 'stale-access',
        refreshToken: 'rt-1',
        expiresAt: '2099-01-01T00:00:00Z',
        user: { id: 'user-1', email: 'normal@example.com' },
      })
    );

    let refreshCalls = 0;
    server.use(
      http.post(`${API_BASE}/api/auth/refresh`, async ({ request }) => {
        refreshCalls += 1;
        const body = (await request.json()) as { refreshToken: string };
        if (refreshCalls > 1 || body.refreshToken !== 'rt-1') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json({
          accessToken: 'fresh-access',
          refreshToken: 'rt-2',
          expiresAt: '2099-01-01T00:00:00Z',
          user: { id: 'user-1', email: 'normal@example.com' },
        });
      }),
      http.get(`${API_BASE}/api/subscriptions`, ({ request }) => {
        if (request.headers.get('Authorization') !== 'Bearer fresh-access') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json([]);
      }),
      http.get(`${API_BASE}/api/subscriptions/summary`, ({ request }) => {
        if (request.headers.get('Authorization') !== 'Bearer fresh-access') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json({
          monthlyTotal: 1413,
          activeCount: 1,
          nextBilling: null,
          categoryTotals: [],
          monthlySeries: [],
          hasMixedCycles: false,
          monthOverMonthDelta: null,
        });
      }),
      http.get(`${API_BASE}/api/subscriptions/reminders`, ({ request }) => {
        if (request.headers.get('Authorization') !== 'Bearer fresh-access') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json([]);
      }),
      http.get(`${API_BASE}/api/receipts`, ({ request }) => {
        if (request.headers.get('Authorization') !== 'Bearer fresh-access') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json([]);
      }),
      http.get(`${API_BASE}/api/gmail/status`, async ({ request }) => {
        if (request.headers.get('Authorization') !== 'Bearer fresh-access') {
          // Simulate a late 401 arriving after refresh already finished
          await new Promise((resolve) => setTimeout(resolve, 35));
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json({ connected: false, status: 'disconnected' });
      })
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });
    await new Promise((resolve) => setTimeout(resolve, 60));
    expect(refreshCalls).toBe(1);
    expect(screen.getByRole('button', { name: '登出' })).toBeInTheDocument();
  });

  it('proactively refreshes an expired JWT before firing dashboard requests and gates unverified UI', async () => {
    const expiredPayload = btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) - 120 }))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '');
    const expiredJwt = `hdr.${expiredPayload}.sig`;

    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: expiredJwt,
        refreshToken: 'rt-exp',
        expiresAt: '2020-01-01T00:00:00Z',
        user: { id: 'user-1', email: 'normal@example.com' },
      })
    );

    const seenAuthHeaders: string[] = [];
    server.use(
      http.post(`${API_BASE}/api/auth/refresh`, async () => {
        await new Promise((resolve) => setTimeout(resolve, 25));
        return new HttpResponse(null, { status: 401 });
      }),
      http.get(`${API_BASE}/api/subscriptions`, ({ request }) => {
        seenAuthHeaders.push(request.headers.get('Authorization') ?? '');
        return HttpResponse.json([]);
      })
    );

    render(<App />);

    // While verifying, dashboard NT$0 and 登出 must NOT be rendered
    expect(screen.getByText('正在驗證登入狀態…')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '登出' })).not.toBeInTheDocument();
    expect(screen.queryByText('NT$0')).not.toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('歡迎回來，掌握每一筆訂閱。')).toBeInTheDocument();
    });
    expect(seenAuthHeaders).toEqual([]);
  });

  it('shows retry and re-login on non-401 startup error and recovers on retry', async () => {
    const expiredPayload = btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) - 120 }))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '');
    const expiredJwt = `hdr.${expiredPayload}.sig`;

    localStorage.setItem(
      'subman_auth',
      JSON.stringify({
        accessToken: expiredJwt,
        refreshToken: 'rt-503',
        expiresAt: '2020-01-01T00:00:00Z',
        user: { id: 'user-1', email: 'normal@example.com' },
      })
    );

    let attempt = 0;
    server.use(
      http.post(`${API_BASE}/api/auth/refresh`, () => {
        attempt += 1;
        if (attempt === 1) {
          return new HttpResponse(null, { status: 503 });
        }
        return HttpResponse.json({
          accessToken: 'recovered-access',
          refreshToken: 'rt-recovered',
          expiresAt: '2099-01-01T00:00:00Z',
          user: { id: 'user-1', email: 'normal@example.com' },
        });
      }),
      http.get(`${API_BASE}/api/subscriptions`, () => HttpResponse.json([])),
      http.get(`${API_BASE}/api/subscriptions/summary`, () =>
        HttpResponse.json({
          monthlyTotal: 500,
          activeCount: 1,
          nextBilling: null,
          categoryTotals: [],
          monthlySeries: [],
          hasMixedCycles: false,
          monthOverMonthDelta: null,
        })
      ),
      http.get(`${API_BASE}/api/subscriptions/reminders`, () => HttpResponse.json([])),
      http.get(`${API_BASE}/api/receipts`, () => HttpResponse.json([])),
      http.get(`${API_BASE}/api/gmail/status`, () =>
        HttpResponse.json({ connected: false, status: 'disconnected' })
      )
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: '重試' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: '重新登入' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '重試' }));

    await waitFor(() => {
      expect(screen.getByText('NT$500')).toBeInTheDocument();
    });
  });

  it('preserves localStorage auth and stays on retry screen when data API returns 401 and refresh returns 503', async () => {
    const authSnapshot = JSON.stringify({
      accessToken: 'stale-access',
      refreshToken: 'rt-valid',
      expiresAt: '2099-01-01T00:00:00Z',
      user: { id: 'user-1', email: 'normal@example.com' },
    });
    localStorage.setItem('subman_auth', authSnapshot);

    server.use(
      http.get(`${API_BASE}/api/subscriptions`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/subscriptions/summary`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/subscriptions/reminders`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/receipts`, () => new HttpResponse(null, { status: 401 })),
      http.get(`${API_BASE}/api/gmail/status`, () => new HttpResponse(null, { status: 401 })),
      http.post(`${API_BASE}/api/auth/refresh`, () => new HttpResponse(null, { status: 503 }))
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('無法連線至伺服器，請稍後重試。')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: '重試' })).toBeInTheDocument();
    });

    expect(localStorage.getItem('subman_auth')).toBe(authSnapshot);
    expect(screen.queryByText('歡迎回來，掌握每一筆訂閱。')).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText(/新增 Netflix/)).not.toBeInTheDocument();

    // Keyboard shortcuts (/, Ctrl+K, n) must not open modals while unverified
    fireEvent.keyDown(window, { key: '/' });
    expect(screen.queryByPlaceholderText(/搜尋訂閱名稱/)).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    expect(screen.queryByPlaceholderText(/搜尋訂閱名稱/)).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'n' });
    expect(screen.queryByText('新增訂閱')).not.toBeInTheDocument();
  });

  it('allows selecting a custom badge color when creating or editing a subscription', async () => {
    let savedPayload: Record<string, unknown> | null = null;
    let createdItem: Record<string, unknown> | null = null;
    server.use(
      http.get(`${API_BASE}/api/subscriptions`, () =>
        HttpResponse.json(createdItem ? [createdItem] : [])
      ),
      http.post(`${API_BASE}/api/subscriptions`, async ({ request }) => {
        savedPayload = (await request.json()) as Record<string, unknown>;
        createdItem = {
          id: 'sub-color-1',
          name: String(savedPayload.name ?? 'Grok Premium'),
          amount: Number(savedPayload.amount ?? 1090),
          currency: String(savedPayload.currency ?? 'TWD'),
          cycle: 'monthly',
          billingDay: 30,
          billingMonth: null,
          category: '工具',
          status: 'active',
          remindBeforeDays: 3,
          startDate: '2026-12-17',
          lastUsedDate: null,
          monthlyAverage: 1090,
          nextBillingDate: '2026-12-30',
          daysUntilBilling: 13,
          yearlySavings: 13080,
          color: savedPayload.color ?? null,
        };
        return HttpResponse.json(createdItem, { status: 201 });
      })
    );

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('NT$1,413')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /新增訂閱/ }));
    fireEvent.click(screen.getByRole('button', { name: '找不到？自己新增' }));

    fireEvent.change(screen.getByLabelText('服務名稱'), { target: { value: 'Grok Premium' } });
    fireEvent.change(screen.getByLabelText(/金額/), { target: { value: '1090' } });
    fireEvent.click(screen.getByRole('button', { name: '顏色：琥珀金' }));
    fireEvent.click(screen.getByRole('button', { name: '儲存' }));

    await waitFor(() => {
      expect(savedPayload).not.toBeNull();
      expect(savedPayload?.color).toBe('amber');
    });

    await waitFor(() => {
      expect(screen.getByText('Grok Premium')).toBeInTheDocument();
    });
    const row = screen.getByText('Grok Premium').closest('li');
    expect(row?.querySelector('.bg-warning')).not.toBeNull();
  });
});
