# 系統架構與業務規則

## 架構總覽：C# 主後端 + Python 解析 Worker

本專案採用單一主後端搭配獨立解析 Worker 的混寫架構，兩者共用同一個 PostgreSQL 17 資料庫，但透過資料表切分職責，互不直接呼叫 API：

| 服務 | 語言 / 框架 | 職責 | 邊界限制 |
| --- | --- | --- | --- |
| 前端 | React + TypeScript | UI 呈現、圖表、收據確認卡片 | 不直接呼叫 Python、不直接存取 DB |
| 主後端 | .NET 10 / ASP.NET Core | 登入授權（JWT）、訂閱 CRUD、金額與扣款日計算、提醒排程、匯出匯入、確認 `parsed_receipts` 後寫入正式表 | 不負責 Gmail 掃信與 Regex 解析 |
| 解析 Worker | Python 3.13 | 定期掃描指定寄件人收據信、解析金額與日期、寫入 `parsed_receipts`（`pending`）、刷新 Gmail OAuth Token | 不對外開放 API、不直接寫入正式訂閱表、不處理登入 |
| 資料庫 | PostgreSQL 17 | 唯一資料來源，透過 `parsed_receipts` 與 `gmail_tokens` 交接 | — |

### 為什麼透過 `parsed_receipts` 暫存表交接？

1. **降低跨服務耦合**：Python Worker 不需要開對外 HTTP API，省去額外的服務間驗證、重試與暴露風險。
2. **資料安全與可追溯**：信件解析難免有誤差，所有解析結果先以 `pending` 寫入 `parsed_receipts`，必須經由使用者在前端確認後，才由 C# 後端寫入正式訂閱表。

---

## 認證與安全設計

- **帳號密碼與 Token**：採用 ASP.NET Core Identity（PBKDF2 雜湊），簽發 JWT Access Token（1 小時）與 Refresh Token（7 天）。
- **Demo 帳號**：首次啟動自動建立 `demo@subman.app` 與 5 筆示範訂閱資料，方便快速試用。
- **Gmail OAuth Token 加密**：
  - 僅申請最小權限 `gmail.readonly`。
  - 由 C# 端完成第一次 OAuth 授權，並以 **AES-256-GCM** 加密 Refresh Token 存入 `gmail_tokens` 表。
  - 加密金鑰透過環境變數 `GMAIL_TOKEN_ENCRYPTION_KEY` 注入，不進入程式碼或版本控制。
  - Python Worker 讀取加密 Token 並負責過期刷新與重新加密寫回。

---

## 資料模型與核心業務規則

### 1. 金額精確度與月均換算

- 所有金額欄位統一使用 `decimal(18,2)`（C# `decimal` / PostgreSQL `numeric(18,2)`），禁止使用 `float` 或 `double`。
- 總額計算與所有圖表（圓餅圖、長條圖）共用同一套月均換算函式：
  - 月繳：`amount / 1`
  - 季繳：`amount / 3`
  - 年繳：`amount / 12`

### 2. 下次扣款日與月底邊界處理

- 訂閱資料包含 `billingDay`（1–31）與 `billingMonth`（1–12，年繳專用，月繳/季繳為 `null`）。
- 依週期推進（月繳 +1 個月、季繳 +3 個月、年繳 +12 個月）時，若目標月份天數少於 `billingDay`，**夾取至該月最後一天**（例如 1 月 31 日的下一次為 2 月 28 日或閏年 29 日，不進位至 3 月）。

### 3. 圖表顯示規則

- **0 筆**：顯示空狀態與新增入口，不顯示圖表。
- **1 筆**：僅顯示摘要數字，不繪製圖表。
- **2 筆以上**：於支出分析頁顯示類別占比圓餅圖與月均支出長條圖。

### 4. Gmail 收據去重規則

- 透過 `gmailMessageId` 防止同一封信重複寫入 `parsed_receipts`。
- 透過「品項名稱 + 金額 + 扣款日」比對既有手動訂閱或同體系扣款（如 YouTube Premium 與 Google Play），避免重複入帳。

---

## 測試與 CI 規範

- **後端（xUnit）**：必測月均換算、下次扣款日（含 31 號月底邊界）、取消後總額重算。
- **前端（Vitest + RTL + MSW）**：必測總額計算與關鍵互動流程。
- **Worker（pytest）**：針對 Netflix、Spotify、YouTube、Google Play、Apple 五家測試信件驗證金額與日期解析。
- **CI（GitHub Actions）**：上述三組測試任一失敗即阻擋合併。
