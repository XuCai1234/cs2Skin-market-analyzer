import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Bookmark, Check } from 'lucide-react'
import type { Analysis, WearOption } from '@/api/types'
import { TrendChart } from '@/components/TrendChart'
import { ItemImage } from '@/components/ItemImage'
import type { TrendRange } from '@/preferences'
import { formatMoney, formatPercent, supplyDemandText } from '@/utils/format'
import { cn } from '@/lib/utils'
import { AppPlatformList } from './AppPlatformList'
import { AppAiPanel } from './AppAiPanel'
import { platformUrl } from './platform-links'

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

export function AppProductPage({
  analysis, wears, selectedHash, favorited, favoriteBusy, aiLoading,
  trendRange, showListingCount, onWearSelect, onToggleFavorite, onRequestAi, onRetrySync, onBack,
}: Props) {
  const [tab, setTab] = useState<Tab>('trend')
  const [picked, setPicked] = useState<string | null>(null)
  const prices = analysis.platform_prices || []
  const validPrices = prices.filter((price) => price.sell_price > 0)
  const lowest = validPrices.length ? validPrices.reduce((min, item) => (item.sell_price < min.sell_price ? item : min)) : null
  const active = (picked ? prices.find((item) => item.platform === picked) : null) ?? lowest
  useEffect(() => { setPicked(null) }, [analysis.market_hash_name])

  const metrics = [
    { label: '在售 / 求购', value: analysis.sell_count + ' / ' + analysis.buy_count, sub: supplyDemandText(analysis.supply_demand_ratio), tone: 'text-foreground' },
    { label: '30 日涨跌', value: formatPercent(analysis.change_30d), sub: '7 日均价 ¥' + formatMoney(analysis.avg_price_7d), tone: toneClass(analysis.change_30d) },
    { label: '风险等级', value: analysis.risk_level || '—', sub: '波动率 ' + formatMoney(analysis.volatility), tone: analysis.risk_level === '低' ? 'text-positive' : analysis.risk_level === '高' ? 'text-destructive' : 'text-warning' },
    { label: '24h 成交', value: analysis.transaction_count_24h != null ? analysis.transaction_count_24h + ' 笔' : '—', sub: '折扣 ' + formatPercent(analysis.discount_rate), tone: 'text-foreground' },
  ]

  const tabs: { key: Tab; label: string }[] = [
    { key: 'trend', label: '价格走势' },
    { key: 'platforms', label: '多平台' },
    { key: 'ai', label: 'AI 解读' },
  ]

  return (
    <div className={cn('app-page-in flex min-h-[100dvh] flex-col bg-background', tab === 'ai' ? 'pb-6' : 'pb-24')}>
      <header className="sticky top-0 z-30 bg-background pt-[max(env(safe-area-inset-top),1.75rem)]">
        <div className="flex h-14 items-center justify-between gap-2 px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            onClick={onBack}
            aria-label="返回搜索"
            className="inline-flex size-[34px] shrink-0 items-center justify-center rounded-[10px] border border-border bg-surface-elevated transition-transform duration-200 active:scale-95"
          >
            <ArrowLeft className="size-4" />
          </button>
          <span className="truncate text-[15px] font-semibold">饰品行情</span>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="inline-flex h-[22px] items-center gap-1.5 rounded-full border border-border px-2.5 text-[10px] text-primary">
            <span className="size-[5px] rounded-full bg-positive" />实时
          </span>
          <button
            type="button"
            disabled={favoriteBusy}
            onClick={onToggleFavorite}
            aria-pressed={favorited}
            aria-label={favorited ? '取消收藏' : '收藏饰品'}
            className={cn('inline-flex size-[34px] items-center justify-center rounded-[10px] border', favorited ? 'border-primary bg-primary/10 text-primary' : 'border-border bg-surface-elevated text-foreground')}
          >
            <Bookmark className={cn('size-4', favorited && 'fill-current')} />
          </button>
        </div>
        </div>
      </header>

      <main className="flex flex-1 flex-col gap-4 px-5 pt-2">
        <section className="flex items-center gap-3.5">
          <ItemImage src={analysis.image_url} alt={analysis.name} loading="eager" frameClassName="h-[90px] w-[120px] shrink-0 rounded-2xl border border-border bg-surface-elevated" className="p-1" />
          <div className="flex min-w-0 flex-col gap-2">
            <h1 className="text-[17px] leading-[23px] font-semibold tracking-[-0.3px]">{analysis.name}</h1>
            <p className="text-[11px] text-muted-foreground">在售 {analysis.sell_count} · {prices.length} 平台同步</p>
            {analysis.wear_fallback && (
              <p className="text-[10px] leading-4 text-warning">
                已回退到{wears.find((wear) => wear.hash_name === analysis.wear_fallback?.to)?.name || '其他磨损'}（原磨损暂无报价）
              </p>
            )}
            {wears.length > 1 ? (
              <div role="tablist" aria-label="磨损区间" className="flex gap-2 overflow-x-auto pb-1">
                {wears.slice(0, 4).map((wear) => {
                  const active = wear.hash_name === selectedHash
                  return (
                    <button
                      key={wear.hash_name}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => onWearSelect(wear)}
                      className={cn('inline-flex shrink-0 items-center gap-1 rounded-full border px-3 py-1 text-[11px] transition-colors', active ? 'border-primary bg-primary text-primary-foreground' : 'border-border bg-surface text-muted-foreground')}
                    >
                      {active && <Check className="size-3" />}{wear.name}
                    </button>
                  )
                })}
              </div>
            ) : (
              <span className="w-fit rounded-full border border-border px-2 py-0.5 text-[10px] text-muted-foreground">{wears[0]?.name ?? '默认磨损'}</span>
            )}
          </div>
        </section>

        <section aria-label="价格" className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-[11px] text-muted-foreground">当前最低价</p>
          <div className="mt-1 flex items-end gap-2.5">
            <span className="text-[34px] leading-10 font-semibold tabular-nums tracking-[-0.8px]">¥{formatMoney(analysis.lowest_price)}</span>
            <span className={cn('pb-1 text-xs font-semibold tabular-nums', toneClass(analysis.change_30d))}>{formatPercent(analysis.change_30d)}</span>
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">7 日均价 ¥{formatMoney(analysis.avg_price_7d)}</p>
        </section>

        <section aria-label="市场概览" className="grid grid-cols-2 gap-2">
          {metrics.map((metric) => (
            <article key={metric.label} className="flex flex-col gap-1 rounded-2xl border border-border bg-surface p-3.5">
              <h2 className="text-[10px] text-muted-foreground">{metric.label}</h2>
              <p className={cn('text-lg leading-6 font-semibold tabular-nums', metric.tone)}>{metric.value}</p>
              <p className="truncate text-[10px] tabular-nums text-muted-foreground">{metric.sub}</p>
            </article>
          ))}
        </section>

        <div role="tablist" aria-label="行情详情模块" className="grid grid-cols-3 gap-1 rounded-2xl border border-border bg-surface p-1">
          {tabs.map((item) => {
            const active = item.key === tab
            return (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setTab(item.key)}
                className={cn('h-[30px] rounded-[9px] text-[12px] transition-all duration-200', active ? 'border border-border bg-surface-elevated font-semibold text-foreground' : 'text-muted-foreground')}
              >
                {item.label}
              </button>
            )
          })}
        </div>

        <section aria-label="详细分析" className="flex flex-col gap-3">
          {tab === 'trend' && (analysis.trend_data.length > 0
            ? <TrendChart key={trendRange} points={analysis.trend_data} sync={analysis.history_sync} onRetrySync={onRetrySync} defaultRange={trendRange} showListingCount={showListingCount} />
            : <p className="rounded-2xl border border-border bg-surface p-4 text-xs text-muted-foreground">暂无历史价格数据。</p>)}

          {tab === 'platforms' && <AppPlatformList prices={prices} marketHashName={analysis.market_hash_name ?? analysis.name} onSelect={setPicked} />}

          {tab === 'ai' && <AppAiPanel report={analysis.ai_report} loading={aiLoading} onRequest={onRequestAi} />}
        </section>
      </main>

      {tab !== 'ai' && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface px-5 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
          <div className="flex items-center gap-3">
            <div className="min-w-0 flex-1">
              <p className="truncate text-[10px] text-muted-foreground">最低 ¥{formatMoney(analysis.lowest_price)}</p>
              <p className="truncate text-[13px] font-semibold">{active ? active.platform + ' ' + (active.platform === lowest?.platform ? '最低价' : '报价') : '暂无平台报价'}</p>
            </div>
            {active ? (
              <a
                href={platformUrl(active.platform, analysis.market_hash_name ?? analysis.name)}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex h-[46px] shrink-0 items-center justify-center gap-2 rounded-[14px] bg-primary px-6 text-sm font-semibold text-primary-foreground transition-transform duration-200 active:scale-[0.98]"
              >
                去 {active.platform} 购买<ArrowRight className="size-4" />
              </a>
            ) : (
              <button
                type="button"
                onClick={() => setTab('platforms')}
                className="inline-flex h-[46px] shrink-0 items-center justify-center gap-2 rounded-[14px] bg-primary px-6 text-sm font-semibold text-primary-foreground transition-transform duration-200 active:scale-[0.98]"
              >
                查看平台<ArrowRight className="size-4" />
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
