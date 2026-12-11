import { describe, expect, it } from 'vitest';
import {
  calculateMonthlyTotal,
  formatCurrencyTwd,
  toMonthlyEquivalent,
  toYearlySavings,
} from './subscriptionMath';

describe('subscriptionMath', () => {
  it('converts monthly, quarterly, and yearly amounts to monthly equivalent', () => {
    expect(toMonthlyEquivalent(390, 'monthly')).toBe(390);
    expect(toMonthlyEquivalent(300, 'quarterly')).toBe(100);
    expect(toMonthlyEquivalent(300, 'yearly')).toBe(25);
  });

  it('calculates yearly savings accurately', () => {
    expect(toYearlySavings(390, 'monthly')).toBe(4680);
    expect(toYearlySavings(300, 'quarterly')).toBe(1200);
    expect(toYearlySavings(300, 'yearly')).toBe(300);
  });

  it('sums only active subscriptions in monthly total', () => {
    const total = calculateMonthlyTotal([
      { amount: 390, cycle: 'monthly', status: 'active' },
      { amount: 149, cycle: 'monthly', status: 'active' },
      { amount: 300, cycle: 'yearly', status: 'active' },
      { amount: 650, cycle: 'monthly', status: 'cancelled' },
    ]);

    expect(total).toBe(564);
  });

  it('formats TWD as NT$390', () => {
    expect(formatCurrencyTwd(390)).toBe('NT$390');
    expect(formatCurrencyTwd(1417)).toBe('NT$1,417');
    expect(formatCurrencyTwd(25.5)).toBe('NT$25.50');
  });
});
