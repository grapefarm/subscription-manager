import type { SubscriptionCycle } from '../utils/subscriptionMath';

export interface PresetService {
  id: string;
  name: string;
  defaultAmount: number;
  cycle: SubscriptionCycle;
  category: string;
  cancelSteps: string;
}

export const PRESET_SERVICES: PresetService[] = [
  {
    id: 'netflix',
    name: 'Netflix',
    defaultAmount: 390,
    cycle: 'monthly',
    category: '影音',
    cancelSteps: '登入 Netflix 網頁版 → 右上角頭像「帳戶」→ 點擊「取消會員資格」並確認。',
  },
  {
    id: 'spotify',
    name: 'Spotify',
    defaultAmount: 149,
    cycle: 'monthly',
    category: '音樂',
    cancelSteps: '登入 Spotify 帳戶頁面 → 你的方案 → 點擊「變更方案」→ 往下滑選擇「取消 Premium」。',
  },
  {
    id: 'youtube',
    name: 'YouTube',
    defaultAmount: 199,
    cycle: 'monthly',
    category: '影音',
    cancelSteps: '開啟 YouTube → 右上角頭像「購買內容與會員資格」→ 管理會員資格 → 停用。',
  },
  {
    id: 'icloud',
    name: 'iCloud+',
    defaultAmount: 300,
    cycle: 'yearly',
    category: '雲端',
    cancelSteps: 'iPhone「設定」→ 點擊最上方 Apple ID →「訂閱項目」→ 選擇 iCloud+ → 取消訂閱或降級方案。',
  },
  {
    id: 'chatgpt',
    name: 'ChatGPT',
    defaultAmount: 650,
    cycle: 'monthly',
    category: '工具',
    cancelSteps: '登入 ChatGPT → 左下角頭像「Settings」→「Subscription」→「Manage」→ 取消方案。',
  },
  {
    id: 'disney-plus',
    name: 'Disney+',
    defaultAmount: 270,
    cycle: 'monthly',
    category: '影音',
    cancelSteps: '登入 Disney+ → 個人資料「帳戶」→ 選擇訂閱方案 → 點擊「取消訂閱」。',
  },
  {
    id: 'google-one',
    name: 'Google One',
    defaultAmount: 650,
    cycle: 'yearly',
    category: '雲端',
    cancelSteps: '開啟 one.google.com → 左側「設定」→ 點擊「取消會員資格」。',
  },
  {
    id: 'microsoft-365',
    name: 'Microsoft 365',
    defaultAmount: 2190,
    cycle: 'yearly',
    category: '工具',
    cancelSteps: '登入 account.microsoft.com/services → 找到 Microsoft 365 →「管理」→「取消訂閱」。',
  },
  {
    id: 'notion',
    name: 'Notion',
    defaultAmount: 320,
    cycle: 'monthly',
    category: '工具',
    cancelSteps: '開啟 Notion「Settings & members」→「Billing」→ 點擊「Downgrade to Free」。',
  },
  {
    id: 'playstation-plus',
    name: 'PlayStation Plus',
    defaultAmount: 1788,
    cycle: 'yearly',
    category: '遊戲',
    cancelSteps: '登入 PlayStation Store 網頁版 → 帳戶設定「訂閱管理」→ 選擇 PlayStation Plus →「取消訂閱」。',
  },
];

export const SUBSCRIPTION_CATEGORIES = ['影音', '音樂', '雲端', '工具', '遊戲', '其他'] as const;
