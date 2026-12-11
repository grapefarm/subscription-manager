# 設計系統與 Token 規範

## 設計原則

- **紙色與留白**：以溫潤紙色為底、墨色為字、深綠為主色，層級依靠留白與 `1px` 細線區分，不使用大面積陰影、漸層背景或毛玻璃效果。
- **單欄專注**：主內容區最大寬度固定 `640px` 水平置中，桌面與手機維持一致的閱讀動線。
- **資訊結構**：首頁第一屏優先回答「本月總扣款金額」與「下一筆扣款項目」，訂閱清單依下次扣款日由近到遠排列，底部固定快速新增輸入框。
- **純淨圖示**：全站統一使用 Lucide 線性圖示（線寬 `1.8`），不使用 emoji 字元充當介面圖示；服務識別使用單色品牌字母色塊。

---

## Tailwind CSS v4 `@theme` Token

前端採用 Tailwind CSS 4.3.5 CSS-first 設定，所有顏色、字體與圓角皆透過以下語意 Token 引用：

```css
@theme {
  /* Surface */
  --color-bg: #FBFCFB;
  --color-surface: #FFFFFF;
  --color-surface-subtle: #E6EFE9;
  --color-surface-hover: #F2F6F3;
  --color-surface-pressed: #E6EFE9;
  --color-inverse: #17352B;
  --color-inverse-hover: #1E4536;

  /* Ink */
  --color-ink: #14201B;
  --color-ink-secondary: #526158;
  --color-ink-tertiary: #6B7A70;
  --color-ink-disabled: #9AA79E;
  --color-ink-inverse: #FFFFFF;
  --color-ink-inverse-secondary: #BFD3C7;

  /* Border */
  --color-border: #E3EAE5;
  --color-border-subtle: #EDF0ED;
  --color-border-strong: #CBD8CF;
  --color-border-inverse: #2A5240;

  /* Primary & Semantic */
  --color-primary: #17352B;
  --color-primary-foreground: #FFFFFF;
  --color-accent-soft: #E6EFE9;
  --color-warning: #D97706;
  --color-warning-bg: #FDF3E3;
  --color-danger: #B42318;
  --color-danger-bg: #FBF0EF;
  --color-success: #1A6B4A;
  --color-success-bg: #EAF4EE;

  /* Typography */
  --font-serif: "Noto Serif TC", "Songti TC", serif;
  --font-sans: "Noto Sans TC", system-ui, -apple-system, sans-serif;

  /* Radius & Shadow */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 12px;
  --radius-xl: 16px;
  --shadow-pop: 0 8px 24px rgba(20, 32, 27, 0.10);
  --shadow-bar: 0 -1px 0 #E3EAE5;
}
```

---

## 版面與元件規範

- **字體與數字對齊**：標題使用 `Noto Serif TC`，內文使用 `Noto Sans TC`；所有金額與數字啟用 `font-variant-numeric: tabular-nums` 確保右緣對齊。
- **間距基準**：以 `4px` 為基礎（`4 / 8 / 12 / 16 / 20 / 24 / 32 / 40 / 48px`）。
- **觸控目標**：主要按鈕與輸入框最小高度 `44px`。
- **動效與無障礙**：微動畫控制在 `150ms–250ms`，並尊重 `prefers-reduced-motion`。
- **圖表配色（支出分析頁）**：Recharts 序列色固定取自 Token 色盤（`#17352B`、`#5B7A68`、`#9AB3A4`、`#D97706`、`#3693F3`、`#CC0000`）。
