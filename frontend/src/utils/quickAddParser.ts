import { PRESET_SERVICES } from '../data/presetServices';
import type { SubscriptionCycle } from './format';

export interface QuickAddDraft {
  matched: boolean;
  name: string;
  amount: string;
  cycle: SubscriptionCycle;
  billingDay: string;
  category: string;
}

export function parseQuickAddText(rawInput: string): QuickAddDraft {
  const trimmed = rawInput.trim();
  const cleaned = trimmed.replace(/^新增\s*/i, '').trim();

  let cycle: SubscriptionCycle = 'monthly';
  if (/每年|年繳|yearly/i.test(cleaned)) {
    cycle = 'yearly';
  } else if (/每季|季繳|quarterly/i.test(cleaned)) {
    cycle = 'quarterly';
  }

  const dayMatch = cleaned.match(/(\d{1,2})\s*(?:號|日)/);
  const parsedDay = dayMatch ? Number(dayMatch[1]) : 15;
  const billingDay =
    Number.isInteger(parsedDay) && parsedDay >= 1 && parsedDay <= 31
      ? String(parsedDay)
      : '15';

  const withoutCycleAndDay = cleaned
    .replace(/每年|年繳|yearly|每季|季繳|quarterly|每月|月繳|monthly/gi, ' ')
    .replace(/\d{1,2}\s*(?:號|日)\s*扣?/g, ' ')
    .replace(/NT\$|\$/gi, ' ')
    .trim();

  const amountMatch = withoutCycleAndDay.match(/(\d+(?:\.\d{1,2})?)/);
  const amount = amountMatch ? amountMatch[1] : '';

  const namePart = withoutCycleAndDay
    .replace(/(\d+(?:\.\d{1,2})?)/g, ' ')
    .replace(/[，,。、]+/g, ' ')
    .trim();

  const preset = PRESET_SERVICES.find((service) => {
    const lower = service.name.toLowerCase();
    return (
      namePart.toLowerCase().includes(lower) ||
      cleaned.toLowerCase().includes(lower)
    );
  });

  const name = preset?.name ?? (namePart || cleaned);
  const category = preset?.category ?? '其他';
  const matched = Boolean(name && amount);

  return {
    matched,
    name,
    amount,
    cycle: preset && !/每年|年繳|每季|季繳|每月|月繳/.test(cleaned) ? preset.cycle : cycle,
    billingDay,
    category,
  };
}
