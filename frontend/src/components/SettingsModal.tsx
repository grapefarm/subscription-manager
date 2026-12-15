import { useState, type ChangeEvent } from 'react';
import { AlertTriangle, Mail, Unlink, X } from 'lucide-react';
import type { GmailStatus } from '../api/gmail';
import type { ExportedSubscription } from '../api/subscriptions';

interface SettingsModalProps {
  submitting: boolean;
  error: string | null;
  gmailStatus: GmailStatus | null;
  gmailSubmitting: boolean;
  gmailError: string | null;
  onClose: () => void;
  onExport: () => Promise<void>;
  onImport: (items: ExportedSubscription[]) => Promise<void>;
  onCreateSampleReceipt: () => Promise<void>;
  onConnectGmail: () => Promise<void>;
  onDisconnectGmail: () => Promise<void>;
}

export function SettingsModal({
  submitting,
  error,
  gmailStatus,
  gmailSubmitting,
  gmailError,
  onClose,
  onExport,
  onImport,
  onCreateSampleReceipt,
  onConnectGmail,
  onDisconnectGmail,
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

        {!gmailStatus?.isDemo && (gmailStatus || gmailError) && (
          <section className="space-y-3 pt-4 border-t border-border-subtle">
            <h3 className="text-h3 text-ink">Gmail 收據同步</h3>

            {gmailStatus?.status === 'revoked' && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-lg bg-warning-bg px-3.5 py-2.5 text-body-sm text-warning"
              >
                <AlertTriangle size={20} strokeWidth={1.8} aria-hidden="true" className="shrink-0" />
                <span>Gmail 連結已失效，請重新連結</span>
              </div>
            )}

            {gmailStatus?.status === 'disconnected' && (
              <>
                <p className="text-body-sm text-ink-secondary">
                  僅申請唯讀權限（gmail.readonly），只掃描最近 35 天五家訂閱收據信。目前為 Google 測試模式，連結可能每週失效，屆時需重新連結。
                </p>
                <button
                  type="button"
                  disabled={gmailSubmitting}
                  onClick={() => void onConnectGmail()}
                  className="inline-flex items-center gap-2 h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
                >
                  <Mail size={20} strokeWidth={1.8} />
                  <span>{gmailSubmitting ? '前往授權...' : '連結 Gmail'}</span>
                </button>
              </>
            )}

            {gmailStatus?.status === 'active' && (
              <>
                <p className="text-body-sm text-ink-secondary">
                  已連結 Gmail（唯讀收據掃描）。上次掃描時間：
                  {gmailStatus.lastScannedAt
                    ? new Date(gmailStatus.lastScannedAt).toLocaleString('zh-TW')
                    : '尚未掃描'}
                </p>
                <p className="text-caption text-ink-secondary">
                  目前為 Google 測試模式，連結可能每週失效；解除連結會保留既有的待確認收據與訂閱。
                </p>
                <button
                  type="button"
                  disabled={gmailSubmitting}
                  onClick={() => void onDisconnectGmail()}
                  className="inline-flex items-center gap-2 h-11 px-5 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer disabled:opacity-60"
                >
                  <Unlink size={20} strokeWidth={1.8} />
                  <span>{gmailSubmitting ? '處理中...' : '解除連結'}</span>
                </button>
              </>
            )}

            {gmailStatus?.status === 'revoked' && (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={gmailSubmitting}
                  onClick={() => void onConnectGmail()}
                  className="inline-flex items-center gap-2 h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer disabled:opacity-60"
                >
                  <Mail size={20} strokeWidth={1.8} />
                  <span>{gmailSubmitting ? '前往授權...' : '重新連結 Gmail'}</span>
                </button>
                <button
                  type="button"
                  disabled={gmailSubmitting}
                  onClick={() => void onDisconnectGmail()}
                  className="inline-flex items-center gap-2 h-11 px-5 rounded-full bg-surface border border-border hover:bg-surface-hover text-ink text-label cursor-pointer disabled:opacity-60"
                >
                  <Unlink size={20} strokeWidth={1.8} />
                  <span>解除連結</span>
                </button>
              </div>
            )}

            {gmailError && (
              <p role="alert" className="text-caption text-danger">
                {gmailError}
              </p>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
