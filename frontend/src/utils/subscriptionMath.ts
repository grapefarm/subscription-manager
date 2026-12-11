export type SubscriptionCycle = 'monthly' | 'quarterly' | 'yearly';
export type SubscriptionStatus = 'active' | 'cancelled';

export interface CalculableSubscription {
  amount: number;
  cycle: SubscriptionCycle;
  status: SubscriptionStatus;
}

export function toMonthlyEquivalent(amount: number, cycle: SubscriptionCycle): number {
  switch (cycle) {
    case 'monthly':
      return Math.round(amount * 100) / 100;
    case 'quarterly':
      return Math.round((amount / 3) * 100) / 100;
    case 'yearly':
      return Math.round((amount / 12) * 100) / 100;
  }
}

export function toYearlySavings(amount: number, cycle: SubscriptionCycle): number {
  switch (cycle) {
    case 'monthly':
      return Math.round(amount * 12 * 100) / 100;
    case 'quarterly':
      return Math.round(amount * 4 * 100) / 100;
    case 'yearly':
      return Math.round(amount * 100) / 100;
  }
}

export function calculateMonthlyTotal(subscriptions: readonly CalculableSubscription[]): number {
  const sum = subscriptions
    .filter((s) => s.status === 'active')
    .reduce((acc, s) => acc + toMonthlyEquivalent(s.amount, s.cycle), 0);
  return Math.round(sum * 100) / 100;
}

export function formatCurrencyTwd(amount: number, currency = 'TWD'): string {
  const rounded = Math.round(amount * 100) / 100;
  const formatted = Number.isInteger(rounded)
    ? rounded.toLocaleString('en-US')
    : rounded.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  return currency.toUpperCase() === 'TWD' ? `NT$${formatted}` : `${currency} ${formatted}`;
}
