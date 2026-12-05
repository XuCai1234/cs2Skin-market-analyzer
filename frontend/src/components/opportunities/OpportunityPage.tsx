import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowRight, Bookmark, Clock3, Database, RefreshCw, Sparkles } from 'lucide-react'
import { api } from '@/api/client'
import type { Opportunity, OpportunityCategory, OpportunityList, User } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { ItemImage } from '@/components/ItemImage'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { APP_SHELL, AUTH_ENABLED } from '@/lib/env'
import { formatError, formatMoney } from '@/utils/format'

interface Props {
  user: User | null
  favoriteTemplateIds: Set<number>
  favoriteMarketHashNames: Set<string>
  onSelect: (item: Opportunity) => void
  onFavorite: (item: Opportunity) => Promise<void>
}

const tabs: Array<{ value: OpportunityCategory; label: string }> = [
  { value: 'overall', label: '综合' },
  { value: 'undervalued', label: '长期低估' },
  { value: 'supply', label: '供给收缩' },
  { value: 'stable', label: '稳健趋势' },
]

export function OpportunityPage({ user, favoriteTemplateIds, favoriteMarketHashNames, onSelect, onFavorite }: Props) {
  const [category, setCategory] = useState<OpportunityCategory>('overall')
  const [data, setData] = useState<OpportunityList | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [favoriteError, setFavoriteError] = useState('')
  const [minPrice, setMinPrice] = useState('')
  const [maxPrice, setMaxPrice] = useState('')
  const [qualifiedOnly, setQualifiedOnly] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const [page, setPage] = useState(1)

  useEffect(() => {
    const controller = new AbortController()
    api.opportunities({
      category,
      priceMin: minPrice ? Number(minPrice) : undefined,
      priceMax: maxPrice ? Number(maxPrice) : undefined,
      minConfidence: qualifiedOnly ? 60 : 0,
      page,
      pageSize: 12,
    }, controller.signal)
      .then(setData)
      .catch((reason) => { if (!controller.signal.aborted) setError(formatError(reason)) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [category, minPrice, maxPrice, qualifiedOnly, page, refreshKey])

  const reload = () => { setLoading(true); setError(''); setRefreshKey((value) => value + 1) }

  if (APP_SHELL) {
    return <section className="flex w-full flex-col gap-4" aria-labelledby="opportunities-title">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-primary">
            <Sparkles className="size-3.5" />
            <span className="text-[11px] font-medium tracking-wider">LONG-TERM SCANNER</span>
          </div>
          <h1 id="opportunities-title" className="mt-1.5 text-[28px] leading-[34px] font-semibold tracking-[-0.6px]">长期市场机会</h1>
          <p className="mt-1 text-[13px] leading-5 text-muted-foreground">量化筛选一年价格、供给与流动性。</p>
        </div>
        <button type="button" aria-label="重新加载" disabled={loading} onClick={reload}
          className="mt-1 inline-flex size-9 shrink-0 items-center justify-center rounded-[10px] border border-border bg-surface-elevated disabled:opacity-60">
          <RefreshCw className={cn('size-4', loading && 'animate-spin')} />
        </button>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <AppStat label="候选池" value={data?.candidate_count ?? '—'} icon={<Database />} />
        <AppStat label="有效机会" value={data?.valid_count ?? '—'} icon={<Sparkles />} />
        <AppStat label="更新时间" value={formatTime(data?.as_of)} icon={<Clock3 />} />
        <AppStat label="数据状态" value={freshnessText(data?.freshness)} icon={<AlertTriangle />} warning={data?.freshness === 'stale'} />
      </div>

      <div role="tablist" aria-label="机会分类" className="grid grid-cols-4 gap-1 rounded-2xl border border-border bg-surface p-1">
        {tabs.map((tab) => {
          const active = category === tab.value
          return <button key={tab.value} type="button" role="tab" aria-selected={active}
            onClick={() => { setLoading(true); setError(''); setPage(1); setCategory(tab.value) }}
            className={cn('h-8 rounded-[9px] text-[12px] transition-colors', active ? 'border border-border bg-surface-elevated font-semibold text-foreground' : 'text-muted-foreground')}>
            {tab.label}
          </button>
        })}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="最低价格" className="h-9 min-w-0 flex-1 rounded-xl bg-surface text-[12px]" inputMode="decimal" placeholder="最低价" value={minPrice} onChange={(event) => { setLoading(true); setError(''); setPage(1); setMinPrice(event.target.value.replace(/[^\d.]/g, '')) }} />
        <Input aria-label="最高价格" className="h-9 min-w-0 flex-1 rounded-xl bg-surface text-[12px]" inputMode="decimal" placeholder="最高价" value={maxPrice} onChange={(event) => { setLoading(true); setError(''); setPage(1); setMaxPrice(event.target.value.replace(/[^\d.]/g, '')) }} />
        <Button size="sm" variant={qualifiedOnly ? 'secondary' : 'outline'} className="h-9 rounded-xl" onClick={() => { setLoading(true); setError(''); setPage(1); setQualifiedOnly((value) => !value) }}>置信度 ≥ 60</Button>
      </div>

      {(error || favoriteError) && <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/5 p-3 text-xs text-destructive">{error || favoriteError}</div>}
      {loading && <div className="grid gap-3">{Array.from({ length: 3 }, (_, index) => <Skeleton key={index} className="h-72 rounded-2xl" />)}</div>}
      {!loading && !error && !data?.items.length && <div className="rounded-2xl border border-border bg-surface p-8 text-center"><Database className="mx-auto mb-3 size-8 text-muted-foreground" /><h2 className="text-sm font-medium">暂无符合条件的机会</h2><p className="mt-1 text-xs text-muted-foreground">后台采集开启并完成一年历史同步后，机会会出现在这里。</p></div>}
      {!loading && !!data?.items.length && <div className="grid gap-3">{data.items.map((item) => <OpportunityCard key={item.market_hash_name} item={item} user={user} favorited={favoriteTemplateIds.has(item.template_id) || favoriteMarketHashNames.has(item.market_hash_name)} onSelect={onSelect} onFavorite={async (selected) => { setFavoriteError(''); try { await onFavorite(selected) } catch (reason) { setFavoriteError(formatError(reason)) } }} />)}</div>}
      {!loading && !!data && data.total > data.page_size && <div className="flex items-center justify-center gap-3 rounded-2xl border border-border bg-surface p-3"><Button size="sm" variant="outline" disabled={page <= 1} onClick={() => { setLoading(true); setPage((value) => value - 1) }}>上一页</Button><span className="text-xs text-muted-foreground">第 {page} / {Math.ceil(data.total / data.page_size)} 页</span><Button size="sm" variant="outline" disabled={page >= Math.ceil(data.total / data.page_size)} onClick={() => { setLoading(true); setPage((value) => value + 1) }}>下一页</Button></div>}
    </section>
  }

  return <section className={cn('mx-auto w-full max-w-7xl', APP_SHELL ? 'space-y-3' : 'space-y-4')} aria-labelledby="opportunities-title">
    <div className="overflow-hidden border border-border bg-surface">
      <div className="border-b border-border bg-[radial-gradient(circle_at_top_right,hsl(var(--primary)/0.13),transparent_42%)] px-4 py-5 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="mb-2 flex items-center gap-2 text-xs font-medium text-primary"><Sparkles className="size-4" />LONG-TERM SCANNER</div>
            <h1 id="opportunities-title" className="text-xl font-semibold tracking-tight sm:text-2xl">长期市场机会</h1>
            <p className="mt-1 max-w-2xl text-xs leading-5 text-muted-foreground">基于一年价格、供给与流动性的量化筛选，不包含赛事、版本或掉落事件。</p>
          </div>
          <Button variant="outline" size="sm" disabled={loading} onClick={() => { setLoading(true); setError(''); setRefreshKey((value) => value + 1) }}><RefreshCw className={cn(loading && 'animate-spin')} />重新加载</Button>
        </div>
      </div>
      <div className="grid grid-cols-2 divide-x divide-border border-b border-border sm:grid-cols-4">
        <Stat label="候选池" value={data?.candidate_count ?? '—'} icon={<Database />} />
        <Stat label="有效机会" value={data?.valid_count ?? '—'} icon={<Sparkles />} />
        <Stat label="更新时间" value={formatTime(data?.as_of)} icon={<Clock3 />} />
        <Stat label="数据状态" value={freshnessText(data?.freshness)} icon={<AlertTriangle />} warning={data?.freshness === 'stale'} />
      </div>
      <div className="flex flex-col gap-3 p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex gap-1 overflow-x-auto">{tabs.map((tab) => <Button key={tab.value} size="sm" variant={category === tab.value ? 'secondary' : 'ghost'} onClick={() => { setLoading(true); setError(''); setPage(1); setCategory(tab.value) }}>{tab.label}</Button>)}</div>
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="最低价格" className="h-8 w-28" inputMode="decimal" placeholder="最低价" value={minPrice} onChange={(event) => { setLoading(true); setError(''); setPage(1); setMinPrice(event.target.value.replace(/[^\d.]/g, '')) }} />
          <Input aria-label="最高价格" className="h-8 w-28" inputMode="decimal" placeholder="最高价" value={maxPrice} onChange={(event) => { setLoading(true); setError(''); setPage(1); setMaxPrice(event.target.value.replace(/[^\d.]/g, '')) }} />
          <Button size="sm" variant={qualifiedOnly ? 'secondary' : 'outline'} onClick={() => { setLoading(true); setError(''); setPage(1); setQualifiedOnly((value) => !value) }}>置信度 ≥ 60</Button>
        </div>
      </div>
    </div>

    {(error || favoriteError) && <div role="alert" className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">{error || favoriteError}</div>}
    {loading && <div className={cn('grid gap-3', !APP_SHELL && 'md:grid-cols-2 xl:grid-cols-3')}>{Array.from({ length: 6 }, (_, index) => <Skeleton key={index} className="h-80" />)}</div>}
    {!loading && !error && !data?.items.length && <div className="border border-dashed border-border p-12 text-center"><Database className="mx-auto mb-3 size-8 text-muted-foreground" /><h2 className="text-sm font-medium">暂无符合条件的机会</h2><p className="mt-1 text-xs text-muted-foreground">后台采集开启并完成一年历史同步后，机会会出现在这里。</p></div>}
    {!loading && !!data?.items.length && <div className={cn('grid gap-3', !APP_SHELL && 'md:grid-cols-2 xl:grid-cols-3')}>{data.items.map((item) => <OpportunityCard key={item.market_hash_name} item={item} user={user} favorited={favoriteTemplateIds.has(item.template_id) || favoriteMarketHashNames.has(item.market_hash_name)} onSelect={onSelect} onFavorite={async (selected) => { setFavoriteError(''); try { await onFavorite(selected) } catch (reason) { setFavoriteError(formatError(reason)) } }} />)}</div>}
    {!loading && !!data && data.total > data.page_size && <div className="flex items-center justify-center gap-3 border border-border bg-surface p-3"><Button size="sm" variant="outline" disabled={page <= 1} onClick={() => { setLoading(true); setPage((value) => value - 1) }}>上一页</Button><span className="text-xs text-muted-foreground">第 {page} / {Math.ceil(data.total / data.page_size)} 页，共 {data.total} 项</span><Button size="sm" variant="outline" disabled={page >= Math.ceil(data.total / data.page_size)} onClick={() => { setLoading(true); setPage((value) => value + 1) }}>下一页</Button></div>}
  </section>
}

function OpportunityCard({ item, user, favorited, onSelect, onFavorite }: { item: Opportunity; user: User | null; favorited: boolean; onSelect: Props['onSelect']; onFavorite: Props['onFavorite'] }) {
  const [saving, setSaving] = useState(false)
  return <Card className={cn('overflow-hidden bg-surface/90', APP_SHELL ? 'rounded-2xl' : 'rounded-none')}>
    <CardHeader className="gap-3 border-b border-border pb-3">
      <div className="flex items-start gap-3">
        <ItemImage src={item.image_url} alt="" frameClassName="h-16 w-24" />
        <div className="min-w-0 flex-1"><CardTitle className="line-clamp-2 text-sm leading-5">{item.name}</CardTitle><div className="mt-2 flex flex-wrap gap-1"><Badge variant={item.eligible ? 'secondary' : 'outline'}>{item.eligible ? '有效机会' : '数据不足'}</Badge>{item.risk_tags.slice(0, 2).map((tag) => <Badge key={tag} variant="outline">{tag}</Badge>)}</div></div>
        <Score value={item.score} />
      </div>
    </CardHeader>
    <CardContent className="space-y-4 pt-4">
      <div className="grid grid-cols-3 gap-2 text-xs"><Metric label="当前价" value={item.current_price == null ? '—' : `¥${formatMoney(item.current_price)}`} /><Metric label="365日位置" value={percentile(item.price_percentile_365d)} /><Metric label="置信度" value={`${item.confidence}%`} /></div>
      <Sparkline points={item.trend} />
      <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs"><MetricRow label="90 日涨跌" value={signed(item.change_90d)} /><MetricRow label="365 日涨跌" value={signed(item.change_365d)} /><MetricRow label="90 日挂单" value={signed(item.listing_change_90d)} /><MetricRow label="最大回撤" value={signed(item.max_drawdown_365d)} /></div>
      <div className="min-h-12 space-y-1 text-[11px] leading-4 text-muted-foreground">{item.reasons.map((reason) => <p key={reason}>· {reason}</p>)}</div>
      <div className="flex gap-2">
        <Button className="flex-1" size="sm" onClick={() => onSelect(item)}>查看分析<ArrowRight /></Button>
        <Button size="icon-sm" variant={favorited ? 'secondary' : 'outline'} title={!user && AUTH_ENABLED ? '登录后可收藏' : favorited ? '取消收藏' : '收藏'} aria-label={favorited ? `取消收藏 ${item.name}` : `收藏 ${item.name}`} disabled={saving || (!user && AUTH_ENABLED)} onClick={async () => { setSaving(true); try { await onFavorite(item) } finally { setSaving(false) } }}><Bookmark className={cn(favorited && 'fill-current')} /></Button>
      </div>
    </CardContent>
  </Card>
}

function Stat({ label, value, icon, warning = false }: { label: string; value: string | number; icon: React.ReactNode; warning?: boolean }) { return <div className="px-4 py-3"><div className="flex items-center gap-1.5 text-[10px] text-muted-foreground"><span className="[&>svg]:size-3">{icon}</span>{label}</div><div className={cn('mt-1 text-sm font-semibold tabular-nums', warning && 'text-warning')}>{value}</div></div> }
function AppStat({ label, value, icon, warning = false }: { label: string; value: string | number; icon: React.ReactNode; warning?: boolean }) {
  return <div className="flex flex-col gap-1 rounded-2xl border border-border bg-surface p-3.5">
    <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground"><span className="[&>svg]:size-3">{icon}</span>{label}</div>
    <div className={cn('text-[15px] leading-6 font-semibold tabular-nums', warning && 'text-warning')}>{value}</div>
  </div>
}

function Metric({ label, value }: { label: string; value: string }) { return <div><div className="text-[10px] text-muted-foreground">{label}</div><div className="mt-0.5 font-medium tabular-nums">{value}</div></div> }
function MetricRow({ label, value }: { label: string; value: string }) { return <div className="flex justify-between gap-2"><span className="text-muted-foreground">{label}</span><span className="font-medium tabular-nums">{value}</span></div> }
function Score({ value }: { value: number }) { return <div className={cn('flex size-11 shrink-0 flex-col items-center justify-center border text-sm font-bold tabular-nums', APP_SHELL && 'rounded-xl', value >= 70 ? 'border-positive/40 bg-positive/10 text-positive' : value >= 50 ? 'border-primary/40 bg-primary/10 text-primary' : 'border-border bg-muted text-muted-foreground')}><span>{value}</span><span className="text-[8px] font-normal">机会分</span></div> }
function Sparkline({ points }: { points: Opportunity['trend'] }) { if (points.length < 2) return <div className="flex h-12 items-center justify-center border border-dashed border-border text-[10px] text-muted-foreground">趋势数据不足</div>; const values = points.map((p) => p.price); const min = Math.min(...values); const max = Math.max(...values); const range = max - min || 1; const path = values.map((value, index) => `${index === 0 ? 'M' : 'L'}${index / (values.length - 1) * 100},${38 - (value - min) / range * 32}`).join(' '); return <svg viewBox="0 0 100 44" preserveAspectRatio="none" className="h-12 w-full overflow-visible border-y border-border/60 py-1" role="img" aria-label="近30个样本价格趋势"><path d={path} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" className="text-primary" /></svg> }
function signed(value: number | null) { return value == null ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(1)}%` }
function percentile(value: number | null) { return value == null ? '—' : `${value.toFixed(0)}%` }
function formatTime(value?: string | null) { if (!value) return '尚未采集'; const date = new Date(value.replace(' ', 'T') + 'Z'); return Number.isNaN(date.getTime()) ? value.slice(0, 16) : date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) }
function freshnessText(value?: OpportunityList['freshness']) { return value === 'fresh' ? '最新' : value === 'stale' ? '待刷新' : value === 'empty' ? '无缓存' : '未知' }
