import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

describe('App Auth & Demo Account', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders login form and logs in with Demo account to display 5 seeded subscriptions', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();

      if (url.endsWith('/api/auth/demo')) {
        return new Response(
          JSON.stringify({
            accessToken: 'fake-jwt-token',
            refreshToken: 'fake-refresh-token',
            expiresAt: '2026-12-11T15:30:00Z',
            user: { id: 'u1', email: 'demo@subman.app' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }

      if (url.endsWith('/api/subscriptions')) {
        return new Response(
          JSON.stringify([
            { id: '1', name: 'Netflix', amount: 390, currency: 'TWD', cycle: 'monthly', billingDay: 15, billingMonth: null, category: '影音', status: 'active', remindBeforeDays: 3, startDate: '2026-06-01', lastUsedDate: null },
            { id: '2', name: 'Spotify', amount: 149, currency: 'TWD', cycle: 'monthly', billingDay: 20, billingMonth: null, category: '音樂', status: 'active', remindBeforeDays: 3, startDate: '2026-02-01', lastUsedDate: null },
            { id: '3', name: 'YouTube', amount: 199, currency: 'TWD', cycle: 'monthly', billingDay: 25, billingMonth: null, category: '影音', status: 'active', remindBeforeDays: 3, startDate: '2026-04-01', lastUsedDate: null },
            { id: '4', name: 'iCloud+', amount: 300, currency: 'TWD', cycle: 'yearly', billingDay: 10, billingMonth: 6, category: '雲端', status: 'active', remindBeforeDays: 3, startDate: '2025-10-01', lastUsedDate: null },
            { id: '5', name: 'ChatGPT', amount: 650, currency: 'TWD', cycle: 'monthly', billingDay: 5, billingMonth: null, category: '工具', status: 'active', remindBeforeDays: 3, startDate: '2026-08-01', lastUsedDate: null },
          ]),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }

      return new Response(null, { status: 404 });
    });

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
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('shows error message when password login fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ message: '帳號或密碼錯誤，請再試一次。' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      })
    );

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
});
