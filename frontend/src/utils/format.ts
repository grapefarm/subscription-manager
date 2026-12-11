export type SubscriptionCycle = 'monthly' | 'quarterly' | 'yearly';
export type SubscriptionStatus = 'active' | 'cancelled';

export function formatCurrencyTwd(amount: number, currency = 'TWD'): string {
  const rounded = Math.round(amount * 100) / 100;
  const formatted = Number.isInteger(rounded)
    ? rounded.toLocaleString('en-US')
    : rounded.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  return currency.toUpperCase() === 'TWD' ? `NT$${formatted}` : `${currency} ${formatted}`;
}
