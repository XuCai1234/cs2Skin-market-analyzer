import { Activity, ArrowDownRight, PackageOpen, ShieldCheck } from 'lucide-react'
import type { Analysis } from '@/api/types'
import { cn } from '@/lib/utils'
import { formatMoney, formatPercent, supplyDemandText } from '@/utils/format'

interface Metric { label: string; value: string; detail?: string; tone?: 'positive' | 'negative' | 'neutral'; icon: React.ReactNode }

function MetricItem({ metric }: { metric: Metric }) {
  return <div className="bg-background px-4 py-3 lg:min-w-36 lg:border-r lg:border-border lg:last:border-r-0">
    <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">{metric.icon}{metric.label}</div>
    <div className={cn('mt-1 text-base font-semibold tabular-nums', metric.tone === 'positive' && 'text-positive', metric.tone === 'negative' && 'text-destructive')}>{metric.value}</div>
    {metric.detail && <div className="mt-0.5 truncate text-[10px] text-muted-foreground">{metric.detail}</div>}
  </div>
}

export function MarketOverview({ analysis }: { analysis: Analysis }) {
  const prices = analysis.platform_prices || []
  const staleCount = prices.filter((price) => price.is_stale).length
  // 在售总量只统计新鲜报价，因此在售数与比价表合计可能不同，这里点明差异来源。
  const supplyDetail = [
    supplyDemandText(analysis.supply_demand_ratio),
    staleCount > 0 ? `另有 ${staleCount} 个过期平台报价未计入在售总量` : '',
  ].filter(Boolean).join(' · ')
  const metrics: Metric[] = [
    { label: '最低售价', value: `¥${formatMoney(analysis.lowest_price)}`, detail: `折扣 ${formatPercent(analysis.discount_rate)}`, tone: (analysis.discount_rate || 0) >= 0 ? 'positive' : 'negative', icon: <ArrowDownRight className="size-3" /> },
    { label: '在售 / 求购', value: `${analysis.sell_count} / ${analysis.buy_count}`, detail: supplyDetail, icon: <PackageOpen className="size-3" /> },
    { label: '30 日涨跌', value: formatPercent(analysis.change_30d), tone: (analysis.change_30d || 0) >= 0 ? 'positive' : 'negative', icon: <Activity className="size-3" /> },
    { label: '风险等级', value: analysis.risk_level, detail: `波动率 ${formatMoney(analysis.volatility)}`, tone: analysis.risk_level === '低' ? 'positive' : analysis.risk_level === '高' ? 'negative' : 'neutral', icon: <ShieldCheck className="size-3" /> },
    { label: '7 日均价', value: `¥${formatMoney(analysis.avg_price_7d)}`, icon: <Activity className="size-3" /> },
    { label: '30 日均价', value: `¥${formatMoney(analysis.avg_price_30d)}`, icon: <Activity className="size-3" /> },
  ]
  if (analysis.transaction_count_24h != null) metrics.push({
    label: '24h 推算成交',
    value: `${analysis.transaction_count_24h} 笔`,
    detail: `${analysis.transaction_observed_hours || 0} 小时覆盖·非成交回执`,
    icon: <Activity className="size-3" />,
  })
  if (analysis.transaction_amount_24h != null) metrics.push({ label: '24h 推算成交额', value: `¥${formatMoney(analysis.transaction_amount_24h)}`, icon: <Activity className="size-3" /> })
  return <section aria-label="市场概览" className="border-b border-border bg-border/70"><div className="grid grid-cols-2 gap-px lg:flex lg:min-w-max lg:gap-0">{metrics.map((metric) => <MetricItem key={metric.label} metric={metric} />)}</div></section>
}
