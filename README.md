# 訂閱管家 (Subscription Manager)

> 打開就知道這個月訂閱總額、下一筆何時扣款、取消哪個最省。

訂閱管家是一個結合 **.NET 10 LTS + React 19 + Python 3.13 + PostgreSQL 17** 的雲端全端訂閱管理應用：日常 CRUD、JWT 登入、計算與確認流程由 C# API 負責；每日 Gmail 收據掃描與解析由 Python Worker 透過 GitHub Actions 定時執行，寫入暫存表 `parsed_receipts` 後由使用者於首頁確認入帳。

---

## Demo 體驗

- **線上展示**：部署於 Render Static Site（可於 Render Blueprint 部署後填入公開連結）
- **Demo 帳號**：`demo@subman.app` / `Demo@1234`（登入頁提供「Demo 帳號一鍵登入」）
- **基準資料**：內建 5 筆使用中訂閱（Netflix、Spotify、YouTube、ChatGPT、iCloud+ 年繳換算），本月月均總額 **`NT$1,413`**（取消 Netflix 後為 **`NT$1,023`**），每日依台北時間自動重置；Demo 帳號不連接真實 Gmail。

> Render 免費方案 Web Service 閒置 15 分鐘後會休眠，首次開啟或登入 Demo 約需等待 **1 分鐘冷啟動**。

---

## 核心功能

- **640px 單欄首頁總覽**：第一屏直覺呈現本月月均總額、使用中筆數與下一筆扣款倒數，支援 390px 手機版與分類篩選。
- **底部快速新增與預設目錄**：輸入自然語言草稿（如 `新增 Netflix 每月 390，15 號扣`）或從常見服務目錄挑選，自動夾取 31 號至當月月底（含 2 月／閏年）。
- **取消試算與使用打卡**：顯示每月／每年可省金額、取消步驟引導與保留已取消紀錄；手動「今天有使用」打卡計算閒置天數，扣款前 3 天顯示站內提醒。
- **支出分析（`/analytics`）**：後端計算類別占比圓餅圖（固定設計 Token 配色）與每月支出趨勢長條圖，外幣（如 USD）獨立計算不混入 NT$ 總額。
- **JSON 匯出／匯入備份**：完整保留 `createdAt`、`updatedAt`、`notes` 與多幣別欄位，整批交易寫入。
- **Gmail 收據自動解析（五家）**：支援 Netflix、Spotify、YouTube、Google Play、Apple Store（TW / EN / JP），AES-256-GCM（`user_id` AAD）加密儲存 Refresh Token，僅寫入 `parsed_receipts` `pending` 待使用者於首頁確認或忽略。

---

## 系統架構

```text
+-------------------+       HTTPS / JWT        +------------------------+
|  React 19 + Vite  | -----------------------> |   .NET 10 Web API      |
|  (Render Static)  |                          |   (Render Web Service) |
+-------------------+                          +-----------+------------+
                                                           |
                                                           | EF Core 10 (Npgsql)
                                                           v
+-------------------+     HTTPS (Gmail REST)   +------------------------+
|  GitHub Actions   | ---> Python 3.13 Worker  |   PostgreSQL 17 (Neon) |
|  UTC 18:00 Cron   |      (gmail_worker.py)   |  subscriptions /       |
|  (Taipei 02:00)   | -----------------------> |  parsed_receipts /     |
+-------------------+   psycopg (pending only) |  gmail_tokens          |
                                               +------------------------+
```

- **語言分工原則**：C# 與 Python 不互相呼叫 API，僅透過 PostgreSQL 共用表（`parsed_receipts`、`gmail_tokens`）交接；Python 不對外開 HTTP API、不直接寫入正式訂閱表、不處理使用者登入。

---

## 技術棧

| 層級 | 技術選型與版本 |
| --- | --- |
| 後端主服務 | .NET 10 LTS（ASP.NET Core Minimal API、EF Core 10、ASP.NET Core Identity、JWT + Refresh Token Rotation） |
| 前端 | React 19.3.1、TypeScript 5.9、Vite 8.4.2、Tailwind CSS 4.3.5（CSS-first）、shadcn/ui、Recharts 3、Lucide Icons |
| 掃信 Worker | Python 3.13、`httpx`、`cryptography`（AES-256-GCM）、`psycopg` 3 |
| 資料庫 | PostgreSQL 17（雲端 Neon / 本地 `postgres:17-alpine`） |
| 排程與 CI | GitHub Actions（3 個 CI Check Job + 每日 `scan-gmail.yml` 掃信排程） |
| 測試 | xUnit（C#）、Vitest + React Testing Library + MSW（前端）、pytest（Python） |

---

## 本地開發（Docker Compose）

使用 Docker Compose 一次啟動 PostgreSQL 17、.NET 10 API 與 Python Worker：

```bash
# 1. 啟動資料庫與後端 API（會自動套用 EF Migration 並建立 Demo 資料）
docker compose up -d --build postgres api

# 2. 啟動前端開發伺服器（Node 26）
cd frontend
npm ci
npm run dev

# 3. 手動觸發一次 Python Worker 解析範例信件或掃描 Gmail
docker compose run --rm worker python gmail_worker.py --user-id 00000000-0000-0000-0000-000000000001 --input-json sample_messages.json --dry-run
# 若已設定環境變數，亦可執行真實掃信模式：
# docker compose run --rm worker python gmail_worker.py --scan-gmail
```

---

## 正式部署步驟（Neon + Render + GitHub Actions + Google OAuth）

### 1. 建立 Neon PostgreSQL 17 資料庫
建立專案後，分別準備兩種格式的連線字串（切勿提交至 Git）：
- **Render（C# Npgsql 格式）**：
  ```text
  Host=<neon-host>;Database=<db>;Username=<user>;Password=<password>;SSL Mode=Require
  ```
- **GitHub Secrets（Python `psycopg` URI 格式）**：
  ```text
  postgresql://<user>:<password>@<neon-host>/<db>?sslmode=require
  ```

### 2. Google Cloud OAuth 設定（Testing 模式）
1. 在 Google Cloud Console 建立專案並啟用 **Gmail API**。
2. OAuth 同意畫面維持 **Testing** 狀態，將測試用 Gmail 加入 Test Users，權限僅勾選 `https://www.googleapis.com/auth/gmail.readonly`。
3. 建立 Web Application OAuth 用戶端，**Authorized redirect URIs** 填入前端 Static Site 回呼網址（由前端接回呼，非 API 網址）：
   ```text
   https://<your-static-site>.onrender.com/auth/gmail/callback
   ```

### 3. Render Blueprint 部署（`render.yaml`）
透過 Render Blueprint 匯入此 repo，建立 **Web Service（`subscription-manager-api`）** 與 **Static Site（`subscription-manager-web`）**，並在 Render 後台填入以下環境變數：
- **API（Web Service）**：
  - `ConnectionStrings__DefaultConnection`（Neon Npgsql 格式）
  - `Jwt__Secret`（至少 32 bytes 隨機密鑰）
  - `Cors__AllowedOrigins__0`（Static Site 網址，如 `https://<your-static-site>.onrender.com`）
  - `GOOGLE_OAUTH_ALLOWED_REDIRECT_URIS`（必填白名單，值為 `https://<your-static-site>.onrender.com/auth/gmail/callback`；未設定時正式環境會拒絕所有 OAuth 連結）
  - `GOOGLE_OAUTH_CLIENT_ID`
  - `GOOGLE_OAUTH_CLIENT_SECRET`
  - `GMAIL_TOKEN_ENCRYPTION_KEY`（32 bytes base64 金鑰）
- **Static Site**：
  - `VITE_API_BASE_URL`（API 網址，如 `https://<your-api>.onrender.com`；build 時讀取，修改後需重新部署）

### 4. GitHub Secrets（每日掃信排程）
在 GitHub Repo **Settings → Secrets and variables → Actions** 新增以下 4 個 Secrets（`GMAIL_TOKEN_ENCRYPTION_KEY` 必須與 Render API 使用同一把）：
- `DATABASE_URL`（Neon `postgresql://...?sslmode=require` 格式）
- `GMAIL_TOKEN_ENCRYPTION_KEY`
- `GOOGLE_OAUTH_CLIENT_ID`
- `GOOGLE_OAUTH_CLIENT_SECRET`

設定完成後可於 GitHub Actions 頁面的 **Scan Gmail Receipts** 手動觸發 `workflow_dispatch` 驗證一次，之後每天 **UTC 18:00（台北時間 02:00）** 自動執行。

---

## 已知限制

- **Google OAuth Testing 模式限制**：`gmail.readonly` 屬於 Google 受限權限，v1 維持 Testing 狀態不送正式審核；Testing 模式下 Refresh Token 約 **7 天後會失效**（`invalid_grant`），畫面會提示重新連結；若需公開開放所有外部使用者不限期使用，須送交 Google OAuth 驗證審查。
- **GitHub Actions 排程特性**：`schedule` 在尖峰時段可能延遲數分鐘至數十分鐘；此外 GitHub 對連續 **60 天無 repo 活動** 的 public repository 會自動停用排程（可手動 `workflow_dispatch` 重新啟用）。
- **收據與扣款偵測範圍**：本系統不串接銀行／信用卡帳單 API，也不會代替使用者取消訂閱；僅解析有寄送電子收據至 Gmail 的指定五家服務（Apple Store 收據須以 Gmail 作為 Apple ID 信箱，不含 iCloud Mail / IMAP）。
- **Render 免費方案冷啟動**：免費 Web Service 閒置 15 分鐘會自動休眠，首次連線約需等待 1 分鐘喚醒。

---

## 測試與 CI

```bash
# 後端 xUnit
cd backend && dotnet test SubscriptionManager.sln -c Release

# 前端型別檢查、建置與 Vitest（MSW mock）
cd frontend && npm run build && npm test

# Python Worker（本地單元測試；CI 另起 PostgreSQL 17 服務驗證完整寫入）
cd worker && pytest -v
```

GitHub Actions CI（`.github/workflows/ci.yml`）包含 `Backend (.NET 10)`、`Frontend (React + Vite)` 與 `Worker (Python 3.13)` 三個必要檢查，全綠通過後才可合併 PR。
