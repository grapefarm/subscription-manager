import { ChartColumn, Plus } from 'lucide-react';
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { SubscriptionSummary } from '../api/auth';
import { formatCurrencyTwd } from '../utils/format';

interface AnalyticsViewProps {
  summary: SubscriptionSummary;
  loading: boolean;
  onAddClick: () => void;
}

const CATEGORY_STYLE: Record<string, { fillVar: string; dotClass: string }> = {
  影音: { fillVar: 'var(--color-chart-video)', dotClass: 'bg-chart-video' },
  音樂: { fillVar: 'var(--color-chart-music)', dotClass: 'bg-chart-music' },
  雲端: { fillVar: 'var(--color-chart-cloud)', dotClass: 'bg-chart-cloud' },
  工具: { fillVar: 'var(--color-chart-tools)', dotClass: 'bg-chart-tools' },
  遊戲: { fillVar: 'var(--color-chart-games)', dotClass: 'bg-chart-games' },
  其他: { fillVar: 'var(--color-chart-other)', dotClass: 'bg-chart-other' },
};

function getCategoryStyle(category: string) {
  return CATEGORY_STYLE[category] ?? CATEGORY_STYLE['其他'];
}

const TOOLTIP_CONTENT_STYLE = {
  backgroundColor: 'var(--color-surface)',
  borderColor: 'var(--color-border)',
  borderRadius: 'var(--radius-md)',
  color: 'var(--color-ink)',
  fontSize: 'var(--text-caption)',
  boxShadow: 'none',
};

const TOOLTIP_ITEM_STYLE = {
  color: 'var(--color-ink)',
};

export function AnalyticsView({ summary, loading, onAddClick }: AnalyticsViewProps) {
  if (loading) {
    return (
      <div className="py-6 space-y-4" aria-label="載入分析資料中">
        <div className="h-24 rounded-xl bg-surface-subtle" />
        <div className="h-64 rounded-xl bg-surface-subtle" />
      </div>
    );
  }

  if (summary.activeCount === 0) {
    return (
      <section className="py-10 text-center space-y-4">
        <div className="inline-flex items-center justify-center w-12 h-12 rounded-full bg-surface-subtle text-ink">
          <ChartColumn size={24} strokeWidth={1.8} aria-hidden="true" />
        </div>
        <h1 className="font-serif text-h1 text-ink">這個月你還沒有任何訂閱紀錄。</h1>
        <p className="text-body-lg text-ink-secondary">
          先加第一筆，加完你就會看到本月總花費與分析。
        </p>
        <button
          type="button"
          onClick={onAddClick}
          className="inline-flex items-center gap-1 h-11 px-5 rounded-full bg-inverse hover:bg-inverse-hover text-ink-inverse text-label cursor-pointer"
        >
          <Plus size={20} strokeWidth={1.8} aria-hidden="true" />
          <span>新增第一筆訂閱</span>
        </button>
      </section>
    );
  }

  const nextBilling = summary.nextBilling;

  return (
    <section className="py-6 space-y-6">
      <header className="space-y-2">
        <h1 className="font-serif text-h1 text-ink">支出分析</h1>
        <p className="text-body-sm text-ink-secondary">
          以下圖表皆以月均金額換算，已取消訂閱不計入。
        </p>
      </header>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="p-4 rounded-xl bg-surface border border-border">
          <p className="text-caption text-ink-secondary">本月總額（月均）</p>
          <p className="mt-1 text-amount-lg text-ink tabular-nums">
            {formatCurrencyTwd(summary.monthlyTotal)}
          </p>
          <p className="mt-1 text-caption text-ink-tertiary">
            共 {summary.activeCount} 筆使用中訂閱
          </p>
        </div>

        {nextBilling && (
          <div className="p-4 rounded-xl bg-surface border border-border">
            <p className="text-caption text-ink-secondary">下次扣款日</p>
            <p className="mt-1 text-h3 text-ink">{nextBilling.name}</p>
            <p className="mt-1 text-caption text-ink-tertiary tabular-nums">
              {nextBilling.nextBillingDate} · {formatCurrencyTwd(nextBilling.amount, nextBilling.currency)}
            </p>
          </div>
        )}
      </div>

      {summary.activeCount === 1 ? (
        <div className="p-6 rounded-xl bg-surface border border-border text-center">
          <p className="text-body text-ink-secondary">
            目前只有 1 筆訂閱，新增第 2 筆後就會顯示類別占比圖表。
          </p>
        </div>
      ) : (
        <>
          <section
            aria-label="類別占比圓餅圖"
            className="p-4 sm:p-6 rounded-xl bg-surface border border-border space-y-4"
          >
            <h2 className="font-serif text-h2 text-ink">類別占比（月均）</h2>

            <div className="w-full h-60">
              <ResponsiveContainer width="100%" height={240} minWidth={240}>
                <PieChart>
                  <Pie
                    data={summary.categoryTotals}
                    dataKey="monthlyAverage"
                    nameKey="category"
                    innerRadius={56}
                    outerRadius={88}
                    paddingAngle={2}
                    isAnimationActive={false}
                  >
                    {summary.categoryTotals.map((entry) => (
                      <Cell
                        key={entry.category}
                        fill={getCategoryStyle(entry.category).fillVar}
                      />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={TOOLTIP_CONTENT_STYLE}
                    itemStyle={TOOLTIP_ITEM_STYLE}
                    formatter={(value) => formatCurrencyTwd(Number(value))}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>

            <ul className="grid grid-cols-2 gap-2 pt-2 border-t border-border-subtle">
              {summary.categoryTotals.map((item) => {
                const style = getCategoryStyle(item.category);
                return (
                  <li
                    key={item.category}
                    className="flex items-center justify-between text-caption text-ink"
                  >
                    <span className="flex items-center gap-2">
                      <span
                        aria-hidden="true"
                        className={`inline-block w-2.5 h-2.5 rounded-full ${style.dotClass}`}
                      />
                      <span>{item.category}</span>
                    </span>
                    <span className="tabular-nums text-ink-secondary">
                      {formatCurrencyTwd(item.monthlyAverage)}（{item.percentage.toFixed(1)}%）
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>

          {summary.hasMixedCycles && summary.monthlySeries.length > 0 && (
            <section
              aria-label="每月支出長條圖"
              className="p-4 sm:p-6 rounded-xl bg-surface border border-border space-y-4"
            >
              <div className="flex items-baseline justify-between gap-2 flex-wrap">
                <h2 className="font-serif text-h2 text-ink">每月支出趨勢（月均）</h2>
                {summary.monthOverMonthDelta !== null && (
                  <span className="text-caption text-ink-secondary tabular-nums">
                    {summary.monthOverMonthDelta > 0
                      ? `比上個月多 ${formatCurrencyTwd(summary.monthOverMonthDelta)}`
                      : summary.monthOverMonthDelta < 0
                        ? `比上個月少 ${formatCurrencyTwd(Math.abs(summary.monthOverMonthDelta))}`
                        : '與上個月持平'}
                  </span>
                )}
              </div>

              <div className="w-full h-60">
                <ResponsiveContainer width="100%" height={240} minWidth={240}>
                  <BarChart data={summary.monthlySeries}>
                    <XAxis dataKey="month" tick={{ fill: 'var(--color-ink-secondary)' }} />
                    <YAxis tick={{ fill: 'var(--color-ink-secondary)' }} />
                    <Tooltip
                      contentStyle={TOOLTIP_CONTENT_STYLE}
                      itemStyle={TOOLTIP_ITEM_STYLE}
                      formatter={(value) => formatCurrencyTwd(Number(value))}
                    />
                    <Bar
                      dataKey="monthlyAverage"
                      name="月均"
                      fill="var(--color-primary)"
                      radius={[6, 6, 0, 0]}
                      maxBarSize={48}
                      isAnimationActive={false}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          )}
        </>
      )}
    </section>
  );
}
