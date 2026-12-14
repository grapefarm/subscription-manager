import { useState, type ChangeEvent } from 'react';
import { X } from 'lucide-react';
import type { ExportedSubscription } from '../api/subscriptions';

interface SettingsModalProps {
  submitting: boolean;
  error: string | null;
  onClose: () => void;
  onExport: () => Promise<void>;
  onImport: (items: ExportedSubscription[]) => Promise<void>;
  onCreateSampleReceipt: () => Promise<void>;
}

export function SettingsModal({
  submitting,
  error,
  onClose,
  onExport,
  onImport,
  onCreateSampleReceipt,
}: SettingsModalProps) {
  const [parseError, setParseError] = useState<string | null>(null);

  async function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    setParseError(null);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as { subscriptions?: ExportedSubscription[] } | ExportedSubscription[];
      const items = Array.isArray(parsed) ? parsed : parsed?.subscriptions;

      if (!Array.isArray(items)) {
        setParseError('JSON 格式錯誤，找不到 subscriptions 清單。');
        return;
      }

      await onImport(items);
    } catch {
      setParseError('無法解析 JSON 檔案，請確認檔案格式。');
    } finally {
      event.target.value = '';
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="資料備份與設定"
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
    >
      <div className="w-full max-w-lg bg-surface border border-border rounded-xl p-6 shadow-pop max-h-full overflow-y-auto space-y-6">
        <div className="flex items-center justify-between pb-4 border-b border-border-subtle">
          <h2 className="font-serif text-h2 text-ink">資料備份與設定</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉設定"
            className="inline-flex items-center justify-center w-11 h-11 rounded-full hover:bg-surface-hover text-ink-secondary cursor-pointer"
          >
            <X size={20} strokeWidth={1.8} />
          </button>
        </div>

        <section className="space-y-2">
          <h3 className="text-h3 text-ink">匯出 JSON 備份</h3>
          <p className="text-body-sm text-ink-secondary">
            將目前所有訂閱紀錄下載為 JSON 檔案，可在其他瀏覽器或裝置還原。
          </p>
          <button
            type="button"
            disabled={submitting}
            onClick={() => void onExport()}
            className="h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
          >
            {submitting ? '處理中...' : '匯出 JSON 備份'}
          </button>
        </section>

        <section className="space-y-2 pt-4 border-t border-border-subtle">
          <h3 className="text-h3 text-ink">匯入 JSON 還原</h3>
          <p className="text-body-sm text-ink-secondary">
            選擇先前匯出的 JSON 備份檔，系統會自動跳過重複項目。
          </p>
          <label className="inline-flex items-center justify-center h-11 px-5 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer">
            <span>選擇 JSON 檔案匯入</span>
            <input
              type="file"
              aria-label="匯入 JSON 備份"
              accept=".json,application/json"
              disabled={submitting}
              onChange={(e) => void handleFileChange(e)}
              className="sr-only"
            />
          </label>

          {(parseError || error) && (
            <p role="alert" className="text-caption text-danger">
              {parseError ?? error}
            </p>
          )}
        </section>

        <section className="space-y-2 pt-4 border-t border-border-subtle">
          <h3 className="text-h3 text-ink">收據暫存流程驗證</h3>
          <p className="text-body-sm text-ink-secondary">
            產生一筆測試待確認收據，可在首頁體驗確認寫入與忽略流程。
          </p>
          <button
            type="button"
            disabled={submitting}
            onClick={() => void onCreateSampleReceipt()}
            className="h-11 px-5 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer disabled:opacity-60"
          >
            產生一筆測試收據
          </button>
        </section>
      </div>
    </div>
  );
}
