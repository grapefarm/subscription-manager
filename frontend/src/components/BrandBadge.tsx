interface BrandBadgeProps {
  name: string;
}

const BRAND_STYLES: Record<string, { bgClass: string; letter: string }> = {
  netflix: { bgClass: 'bg-brand-netflix', letter: 'N' },
  spotify: { bgClass: 'bg-brand-spotify', letter: 'S' },
  youtube: { bgClass: 'bg-brand-youtube', letter: 'Y' },
  'icloud+': { bgClass: 'bg-brand-icloud', letter: 'i' },
  icloud: { bgClass: 'bg-brand-icloud', letter: 'i' },
  chatgpt: { bgClass: 'bg-brand-chatgpt', letter: 'G' },
};

export function BrandBadge({ name }: BrandBadgeProps) {
  const key = name.trim().toLowerCase();
  const matched = BRAND_STYLES[key];
  const bgClass = matched?.bgClass ?? 'bg-primary';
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
