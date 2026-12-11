import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import App from './App';

const API_BASE = 'http://localhost:5000';

const SEEDED_SUBSCRIPTIONS = [
  { id: '1', name: 'Netflix', amount: 390, currency: 'TWD', cycle: 'monthly', billingDay: 15, billingMonth: null, category: '影音', status: 'active', remindBeforeDays: 3, startDate: '2026-06-01', lastUsedDate: null },
  { id: '2', name: 'Spotify', amount: 149, currency: 'TWD', cycle: 'monthly', billingDay: 20, billingMonth: null, category: '音樂', status: 'active', remindBeforeDays: 3, startDate: '2026-02-01', lastUsedDate: null },
  { id: '3', name: 'YouTube', amount: 199, currency: 'TWD', cycle: 'monthly', billingDay: 25, billingMonth: null, category: '影音', status: 'active', remindBeforeDays: 3, startDate: '2026-04-01', lastUsedDate: null },
  { id: '4', name: 'iCloud+', amount: 300, currency: 'TWD', cycle: 'yearly', billingDay: 10, billingMonth: 6, category: '雲端', status: 'active', remindBeforeDays: 3, startDate: '2025-10-01', lastUsedDate: null },
  { id: '5', name: 'ChatGPT', amount: 650, currency: 'TWD', cycle: 'monthly', billingDay: 5, billingMonth: null, category: '工具', status: 'active', remindBeforeDays: 3, startDate: '2026-08-01', lastUsedDate: null },
];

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
  http.get(`${API_BASE}/api/subscriptions`, () =>
    HttpResponse.json(SEEDED_SUBSCRIPTIONS)
  )
);

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  server.resetHandlers();
});

afterAll(() => server.close());

describe('App Auth & Demo Account', () => {
  it('renders login form and logs in with Demo account to display 5 seeded subscriptions', async () => {
    render(<App />);

    expect(screen.getByText('訂閱管家')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Demo 帳號一鍵登入' }));

    await waitFor(() => {
      expect(screen.getByText('已登入，目前共有 5 筆訂閱。')).toBeInTheDocument();
    });

    expect(screen.getByText('Netflix')).toBeInTheDocument();
    expect(screen.getByText('Spotify')).toBeInTheDocument();
    expect(screen.getByText('YouTube')).toBeInTheDocument();
    expect(screen.getByText('iCloud+')).toBeInTheDocument();
    expect(screen.getByText('ChatGPT')).toBeInTheDocument();
  });

  it('shows error message when password login fails', async () => {
    render(<App />);

    fireEvent.change(screen.getByLabelText('電子郵件'), {
      target: { value: 'wrong@subman.app' },
    });
    fireEvent.change(screen.getByLabelText('密碼'), {
      target: { value: 'Wrong1234' },
    });
    fireEvent.click(screen.getByRole('button', { name: '登入' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('帳號或密碼錯誤，請再試一次。');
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
        if (request.headers.get('Authorization') === 'Bearer new-access-token') {
          return HttpResponse.json(SEEDED_SUBSCRIPTIONS);
        }
        return new HttpResponse(null, { status: 401 });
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
      expect(screen.getByText('已登入，目前共有 5 筆訂閱。')).toBeInTheDocument();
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
      http.post(`${API_BASE}/api/auth/refresh`, () => new HttpResponse(null, { status: 401 }))
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('歡迎回來，掌握每一筆訂閱。')).toBeInTheDocument();
    });

    expect(localStorage.getItem('subman_auth')).toBeNull();
  });
});
