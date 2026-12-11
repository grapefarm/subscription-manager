import { describe, expect, it } from 'vitest';
import { parseQuickAddText } from './quickAddParser';

describe('quickAddParser', () => {
  it('parses natural quick-add sentence into a pre-filled draft', () => {
    const draft = parseQuickAddText('新增 Netflix 每月 390，15 號扣');

    expect(draft.matched).toBe(true);
    expect(draft.name).toBe('Netflix');
    expect(draft.amount).toBe('390');
    expect(draft.cycle).toBe('monthly');
    expect(draft.billingDay).toBe('15');
    expect(draft.category).toBe('影音');
  });

  it('falls back gracefully when amount is missing', () => {
    const draft = parseQuickAddText('某個未知服務');

    expect(draft.matched).toBe(false);
    expect(draft.name).toBe('某個未知服務');
    expect(draft.amount).toBe('');
  });
});
