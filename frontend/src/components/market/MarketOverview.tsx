import { Activity, ArrowDownRight, ArrowUpRight, Gauge, PackageOpen, ShieldCheck, WalletCards } from 'lucide-react'
import type { Analysis } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { cn } from '@/lib/utils'
import { formatMoney, formatPercent, supplyDemandText } from '@/utils/format'

interface MetricProps {
  label: string
  value: string
  detail?: string
  tone?: 'positive' | 'negative' | 'neutral'
  icon: React.ReactNode
  badge?: string
  progress?: number
}

function MetricCard({ label, value, detail, tone = 'neutral', icon, badge, progress }: MetricProps) {
  return (
    <Card size="sm" className="min-h-32 bg-card/85 shadow-sm">
      <CardHeader>
        <CardDescription className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1.5">{icon}{label}</span>
          {badge && <Badge variant="secondary">{badge}</Badge>}
        </CardDescription>
        <CardTitle className={cn(
          'text-2xl font-semibold tracking-tight tabular-nums',
          tone === 'positive' && 'text-positive',
          tone === 'negative' && 'text-destructive',
        )}>
          {value}
        </CardTitle>
      </CardHeader>
      {(detail || progress != null) && (
        <CardContent className="mt-auto space-y-2 text-xs text-muted-foreground">
          {detail && <div>{detail}</div>}
          {progress != null && <Progress value={Math.max(0, Math.min(100, progress))} />}
        </CardContent>
      )}
    </Card>
  )
}

export function MarketOverview({ analysis }: { analysis: Analysis }) {
  const changeTone = (analysis.change_7d || 0) >= 0 ? 'positive' : 'negative'
  const discountTone = (analysis.discount_rate || 0) >= 0 ? 'positive' : 'negative'
  const changeIcon = changeTone === 'positive'
    ? <ArrowUpRight className="size-3.5" />
    : <ArrowDownRight className="size-3.5" />

  return (
    <section aria-labelledby="market-overview-title" className="space-y-3">
      <div>
        <h2 id="market-overview-title" className="text-base font-semibold">市场概览</h2>
        <p className="text-xs text-muted-foreground">当前价格、供需、趋势与风险指标</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="当前价格"
          value={`¥${formatMoney(analysis.current_price)}`}
          detail={analysis.steam_price && analysis.steam_price > 0
            ? `Steam 参考 ¥${formatMoney(analysis.steam_price)}`
            : 'Steam 暂无报价'}
          icon={<WalletCards className="size-3.5" />}
        />
        <MetricCard
          label="最低售价"
          value={`¥${formatMoney(analysis.lowest_price)}`}
          detail={`折扣率 ${formatPercent(analysis.discount_rate)}`}
          tone={discountTone}
          icon={<ArrowDownRight className="size-3.5" />}
        />
        <MetricCard
          label="在售 / 求购"
          value={`${analysis.sell_count} / ${analysis.buy_count}`}
          detail={supplyDemandText(analysis.supply_demand_ratio)}
          icon={<PackageOpen className="size-3.5" />}
        />
        <MetricCard
          label="7 日涨跌"
          value={formatPercent(analysis.change_7d)}
          detail={`30 日 ${formatPercent(analysis.change_30d)}`}
          tone={changeTone}
          icon={changeIcon}
        />
        <MetricCard
          label="风险等级"
          tone={analysis.risk_level === '低' ? 'positive' : analysis.risk_level === '高' ? 'negative' : 'neutral'}
          value={analysis.risk_level}
          detail={`波动率 ${formatMoney(analysis.volatility)}`}
          badge={analysis.suggestion}
          icon={<ShieldCheck className="size-3.5" />}
        />
        <MetricCard
          label="流动性"
          value={`${analysis.liquidity_score}`}
          detail="满分 100"
          progress={analysis.liquidity_score}
          icon={<Gauge className="size-3.5" />}
        />
        <MetricCard
          label="7 日均价"
          value={`¥${formatMoney(analysis.avg_price_7d)}`}
          icon={<Activity className="size-3.5" />}
        />
        <MetricCard
          label="30 日均价"
          value={`¥${formatMoney(analysis.avg_price_30d)}`}
          detail={`样本 ${new Set(analysis.trend_data.map((point) => point.localDate.slice(0, 10))).size} 个交易日`}
          icon={<Activity className="size-3.5" />}
        />
        {analysis.volume_24h != null && (
          <MetricCard
            label="24h 成交量"
            value={formatMoney(analysis.volume_24h)}
            icon={<Activity className="size-3.5" />}
          />
        )}
      </div>
    </section>
  )
}
