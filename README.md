# 訂閱管家 (Subscription Manager)

一個專為個人訂閱管理設計的雲端全端 PWA 應用：打開就能掌握本月總扣款金額、下一筆扣款項目與倒數天數，並透過使用打卡與取消試算幫助辨識長期未使用的訂閱。

## 核心功能

- **首頁總覽**：單欄 640px 專注版面，一眼呈現本月總花費、訂閱筆數與下一筆扣款資訊，依下次扣款日由近到遠排序。
- **快速新增與預設目錄**：底部固定快速新增輸入框，支援常見服務預設方案（可自訂價格、週期與扣款日）。
- **取消試算與狀態管理**：顯示每月與每年可省金額、官方取消步驟引導，保留「已取消」歷史紀錄並支援重新啟用。
- **使用打卡與到期提醒**：手動記錄「今天有使用」以計算閒置天數；扣款前 3 天提供提醒標示與後端排程通知。
- **跨裝置同步與匯出**：帳號登入（JWT + Refresh Token）雲端同步，並支援 JSON 匯出與匯入備份。
- **Gmail 收據解析（Phase 2）**：透過 Python 背景 Worker 定期掃描指定服務收據信件（`gmail.readonly`），寫入暫存表待使用者確認後再入帳。

## 技術棧

| 層級 | 技術選型 |
| --- | --- |
| 後端主服務 | .NET 10 LTS (C# 14, ASP.NET Core, EF Core 10) |
| 前端 | React 19.3.1, TypeScript 5.9, Vite 8.4.2, Tailwind CSS 4.3.5, shadcn/ui, Recharts 3 |
| 解析 Worker | Python 3.13（背景排程，不對外提供 API） |
| 資料庫 | PostgreSQL 17（本地 `postgres:17-alpine` / 雲端 Neon） |
| 測試 | xUnit (C#), Vitest + React Testing Library + MSW (Frontend), pytest (Python) |
| 部署與容器 | Docker Compose（本地開發）、Render Blueprint `render.yaml`（正式部署） |

## 專案結構

```text
subscription-manager/
├── backend/            # .NET 10 API (Api, Core, Infrastructure)
├── frontend/           # React + Vite + Tailwind CSS
├── worker/             # Python 3.13 Gmail 收據解析 Worker (Phase 2)
├── docs/               # 架構與設計系統文件
├── docker-compose.yml  # 本地開發三服務編排
└── render.yaml         # Render Blueprint 部署設定
```

## 開發階段規劃

1. **Phase 1 — C# 核心與前端介面**：建立專案骨架、登入與 JWT、Demo 帳號（`demo@subman.app`）、訂閱 CRUD、金額與扣款日計算、單欄首頁與設計 Token、xUnit / Vitest 與 CI。
2. **Phase 2 — Python Gmail 解析 Worker**：串接 Gmail OAuth（`gmail.readonly`）與 AES-256-GCM Token 加密、五家收據解析（Netflix / Spotify / YouTube / Google Play / Apple）、`parsed_receipts` 暫存確認流程與 pytest 驗證。

## 延伸閱讀

- [系統架構與業務規則](docs/architecture.md)
- [設計系統與 Token 規範](docs/design-system.md)
