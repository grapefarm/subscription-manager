import { useState, type FormEvent } from 'react';
import { Check, Plus } from 'lucide-react';

interface BottomQuickAddBarProps {
  onQuickAdd: (text: string) => void;
}

export function BottomQuickAddBar({ onQuickAdd }: BottomQuickAddBarProps) {
  const [text, setText] = useState('');

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = text.trim();
    if (!trimmed) {
      return;
    }
    onQuickAdd(trimmed);
    setText('');
  }

  return (
    <div className="fixed inset-x-0 bottom-0 z-30 bg-bg px-4 pb-3 pt-2">
      <form
        onSubmit={handleSubmit}
        className="max-w-[640px] mx-auto flex items-center gap-3 min-h-14 px-4 py-2 bg-surface border border-border rounded-full shadow-bar"
      >
        <Plus size={20} strokeWidth={1.8} className="text-ink-tertiary shrink-0" aria-hidden="true" />
        <input
          type="text"
          aria-label="快速新增訂閱"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="新增 Netflix 每月 390，15 號扣"
          className="flex-1 min-w-0 bg-transparent text-body text-ink placeholder:text-ink-tertiary focus:outline-none"
        />
        <button
          type="submit"
          aria-label="快速新增"
          className="inline-flex items-center justify-center w-11 h-11 shrink-0 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse cursor-pointer"
        >
          <Check size={20} strokeWidth={1.8} aria-hidden="true" />
        </button>
      </form>
    </div>
  );
}
