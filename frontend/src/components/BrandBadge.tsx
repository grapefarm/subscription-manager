export interface BadgeColorOption {
  id: 'forest' | 'sage' | 'amber' | 'sky' | 'crimson' | 'charcoal';
  label: string;
  bgClass: string;
}

export const BADGE_COLOR_OPTIONS: readonly BadgeColorOption[] = [
  { id: 'forest', label: '深森林綠', bgClass: 'bg-primary' },
  { id: 'sage', label: '鼠尾草綠', bgClass: 'bg-chart-music' },
  { id: 'amber', label: '琥珀金', bgClass: 'bg-warning' },
  { id: 'sky', label: '晴空藍', bgClass: 'bg-brand-icloud' },
  { id: 'crimson', label: '緋紅', bgClass: 'bg-brand-youtube' },
  { id: 'charcoal', label: '炭黑', bgClass: 'bg-brand-netflix' },
] as const;

const COLOR_CLASS_BY_ID: Record<string, string> = Object.fromEntries(
  BADGE_COLOR_OPTIONS.map((option) => [option.id, option.bgClass])
);

interface BrandBadgeProps {
  name: string;
  color?: string | null;
}

const BRAND_STYLES: Record<string, { bgClass: string; letter: string }> = {
  netflix: { bgClass: 'bg-brand-netflix', letter: 'N' },
  spotify: { bgClass: 'bg-brand-spotify', letter: 'S' },
  youtube: { bgClass: 'bg-brand-youtube', letter: 'Y' },
  'icloud+': { bgClass: 'bg-brand-icloud', letter: 'i' },
  icloud: { bgClass: 'bg-brand-icloud', letter: 'i' },
  chatgpt: { bgClass: 'bg-brand-chatgpt', letter: 'G' },
};

export function BrandBadge({ name, color }: BrandBadgeProps) {
  const key = name.trim().toLowerCase();
  const matched = BRAND_STYLES[key];
  const customBgClass = color ? COLOR_CLASS_BY_ID[color.trim().toLowerCase()] : undefined;
  const bgClass = customBgClass ?? matched?.bgClass ?? 'bg-primary';
  const letter = matched?.letter ?? (name.trim().charAt(0).toUpperCase() || '?');

  return (
    <span
      aria-hidden="true"
      className={`inline-flex items-center justify-center w-9 h-9 shrink-0 rounded-md text-ink-inverse text-label font-bold ${bgClass}`}
    >
      {letter}
    </span>
  );
}
