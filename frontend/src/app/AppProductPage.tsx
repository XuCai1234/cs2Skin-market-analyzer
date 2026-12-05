import { useState } from 'react'
import { Activity, ArrowLeft, Bookmark, Check, PackageOpen, ShieldCheck, TrendingDown } from 'lucide-react'
import type { Analysis, WearOption } from '@/api/types'
import { TrendChart } from '@/components/TrendChart'
import { ItemImage } from '@/components/ItemImage'
import type { TrendRange } from '@/preferences'
import { AUTH_ENABLED } from '@/lib/env'
import { formatMoney, formatPercent, supplyDemandText } from '@/utils/format'
import { AppPlatformList } from './AppPlatformList'
import { AppAiPanel } from './AppAiPanel'

type Tab = 'trend' | 'platforms' | 'ai'

interface Props {
  analysis: Analysis
  wears: WearOption[]
  selectedHash: string
  favorited: boolean
  favoriteBusy: boolean
  aiLoading: boolean
  trendRange: TrendRange
  showListingCount: boolean
  onWearSelect: (wear: WearOption) => void
  onToggleFavorite: () => void
  onRequestAi: (personalKey?: string) => void
  onRetrySync: () => void
  onBack: () => void
}

const toneClass = (value: number | null | undefined) =>
  value == null ? 'text-foreground' : value >= 0 ? 'text-positive' : 'text-destructive'

/** Android 应用专用行情结果页：56px 上下文栏 + 2×2 指标 + 三段式结果视图 */
export function AppProductPage({
  analysis, wears, selectedHash, favorited, favoriteBusy, aiLoading,
  trendRange, showListingCount, onWearSelect, onToggleFavorite, onRequestAi, onRetrySync, onBack,
}: Props) {
  const [tab, setTab] = useState<Tab>('trend')
  const prices = analysis.platform_prices || []
  const metrics = [
    { label: '最低售价', value: `¥${formatMoney(analysis.lowest_price)}`, sub: `折扣 ${formatPercent(analysis.discount_rate)}`, tone: toneClass(analysis.discount_rate), icon: <TrendingDown className="size-3.5" /> },
    { label: '在售 / 求购', value: `${analysis.sell_count} / ${analysis.buy_count}`, sub: supplyDemandText(analysis.supply_demand_ratio), tone: 'text-foreground', icon: <PackageOpen className="size-3.5" /> },
    { label: '30 日涨跌', value: formatPercent(analysis.change_30d), sub: `7 日均价 ¥${formatMoney(analysis.avg_price_7d)}`, tone: toneClass(analysis.change_30d), icon: <Activity className="size-3.5" /> },
    { label: '风险与成交', value: analysis.risk_level || '—', sub: analysis.transaction_count_24h != null ? `24h 推算 ${analysis.transaction_count_24h} 笔` : `波动率 ${formatMoney(analysis.volatility)}`, tone: analysis.risk_level === '低' ? 'text-positive' : analysis.risk_level === '高' ? 'text-destructive' : 'text-warning', icon: <ShieldCheck className="size-3.5" /> },
  ]
  const tabs: { key: Tab; label: string }[] = [
    { key: 'trend', label: '价格走势' },
    { key: 'platforms', label: '多平台比价' },
    { key: 'ai', label: 'AI 解读' },
  ]

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-2 border-b border-border bg-surface px-4">
        <div className="flex min-w-0 items-center gap-2.5">
          <button type="button" onClick={onBack} aria-label="返回搜索" className="inline-flex size-9 shrink-0 items-center justify-center rounded border border-border bg-surface-elevated">
            <ArrowLeft className="size-4" />
          </button>
          <span className="truncate text-sm font-semibold">饰品行情</span>
          <span className="shrink-0 rounded-full border border-border bg-surface-elevated px-2 py-0.5 text-[11px] text-primary">实时</span>
        </div>
        {AUTH_ENABLED && (
          <button
            type="button"
            disabled={favoriteBusy}
            onClick={onToggleFavorite}
            aria-pressed={favorited}
            className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded border px-2.5 text-[13px] ${favorited ? 'border-primary bg-primary/10 text-primary' : 'border-border bg-surface-elevated text-foreground'}`}
          >
            <Bookmark className={`size-4 ${favorited ? 'fill-current' : ''}`} />{favorited ? '已收藏' : '收藏'}
          </button>
        )}
      </header>

      <main className="flex flex-1 flex-col gap-4 px-4 pt-4">
        <section className="flex flex-col gap-3 border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <ItemImage src={analysis.image_url} alt={analysis.name} loading="eager" frameClassName="h-16 w-24 shrink-0 rounded-md border border-border bg-surface-elevated" className="p-1" />
            <div className="flex min-w-0 flex-col gap-1">
              <h1 className="text-base leading-6 font-semibold tracking-[-0.2px]">{analysis.name}</h1>
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                <span className="tabular-nums">在售 {analysis.sell_count}</span>
                <span className="text-positive">· {prices.length} 平台同步</span>
              </div>
            </div>
          </div>

          {wears.length > 1 && (
            <div role="tablist" aria-label="磨损区间" className="flex items-center gap-2 overflow-x-auto pb-1">
              {wears.map((wear) => {
                const active = wear.hash_name === selectedHash
                return (
                  <button
                    key={wear.hash_name}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => onWearSelect(wear)}
                    className={`inline-flex shrink-0 items-center gap-1 rounded border px-2.5 py-1.5 text-[13px] ${active ? 'border-primary bg-surface-elevated text-foreground' : 'border-border bg-surface text-muted-foreground'}`}
                  >
                    {active && <Check className="size-3.5 text-primary" />}{wear.name}
                  </button>
                )
              })}
            </div>
          )}
        </section>

        <section aria-label="市场概览" className="grid grid-cols-2 gap-2">
          {metrics.map((metric) => (
            <article key={metric.label} className="flex flex-col gap-1 rounded-md border border-border bg-surface-elevated p-3">
              <header className="flex items-center gap-1 text-muted-foreground">
                {metric.icon}
                <h2 className="text-[11px] font-medium">{metric.label}</h2>
              </header>
              <p className={`font-semibold tabular-nums text-lg leading-6 ${metric.tone}`}>{metric.value}</p>
              <p className="truncate text-[11px] tabular-nums text-muted-foreground">{metric.sub}</p>
            </article>
          ))}
        </section>

        <section aria-label="详细分析" className="flex flex-col gap-3 pb-2">
          <div role="tablist" aria-label="行情详情模块" className="grid grid-cols-3 gap-1 rounded-md border border-border bg-surface-elevated p-1">
            {tabs.map((item) => {
              const active = item.key === tab
              return (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setTab(item.key)}
                  className={`rounded px-2 py-2 text-[13px] font-medium transition-colors ${active ? 'bg-surface text-foreground shadow-sm' : 'text-muted-foreground'}`}
                >
                  {item.label}
                </button>
              )
            })}
          </div>

          {tab === 'trend' && (analysis.trend_data.length > 0
            ? <TrendChart key={trendRange} points={analysis.trend_data} sync={analysis.history_sync} onRetrySync={onRetrySync} defaultRange={trendRange} showListingCount={showListingCount} />
            : <p className="rounded-md border border-border bg-surface p-4 text-xs text-muted-foreground">暂无历史价格数据。</p>)}

          {tab === 'platforms' && <AppPlatformList prices={prices} />}

          {tab === 'ai' && <AppAiPanel report={analysis.ai_report} loading={aiLoading} onRequest={onRequestAi} />}
        </section>
      </main>
    </div>
  )
}
