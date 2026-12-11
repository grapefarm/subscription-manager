import { Wallet } from 'lucide-react';

export default function App() {
  return (
    <div className="min-h-screen bg-bg text-ink">
      <div className="max-w-[640px] mx-auto px-4 py-6">
        <header className="flex items-center justify-between pb-6 border-b border-border-subtle">
          <div className="flex items-center gap-2 text-ink">
            <Wallet size={20} strokeWidth={1.8} aria-hidden="true" />
            <span className="font-serif text-[20px] leading-[28px] font-bold">
              訂閱管家
            </span>
          </div>
        </header>

        <main className="py-10">
          <h1 className="font-serif text-[28px] leading-[36px] font-bold text-ink">
            這個月你還沒有任何訂閱紀錄。
          </h1>
          <p className="mt-3 text-[16px] leading-[26px] text-ink-secondary">
            先加第一筆，加完你就會看到本月總花費。
          </p>
        </main>
      </div>
    </div>
  );
}
