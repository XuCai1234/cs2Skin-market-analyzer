import { useEffect, useState } from 'react'
import { Clock3, ChevronDown, Database, ExternalLink, Radio, RefreshCw, ShieldAlert, Sparkles } from 'lucide-react'
import { api } from '@/api/client'
import type { ValveHealth, ValveImpact, ValveSource, ValveUpdate, ValveUpdateList } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { APP_SHELL } from '@/lib/env'
import { formatError } from '@/utils/format'

const FALLBACK_MARKER = '【AI 研判不可用'
const PAGE_SIZE = 12

const impactTabs: Array<{ value: ValveImpact | 'all'; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'high', label: '高影响' },
  { value: 'medium', label: '中影响' },
  { value: 'low', label: '低影响' },
]

const sourceTabs: Array<{ value: ValveSource | 'all'; label: string }> = [
  { value: 'all', label: '全部来源' },
  { value: 'steam_news', label: 'Steam 公告' },
  { value: 'cs_blog', label: 'CS 博客' },
  { value: 'reddit', label: 'Reddit' },
]

const impactLabel: Record<ValveImpact, string> = {
  high: '高影响',
  medium: '中影响',
  low: '低影响',
  none: '无影响',
}

export function ValvePanel() {
  const [impact, setImpact] = useState<ValveImpact | 'all'>('all')
  const [source, setSource] = useState<ValveSource | 'all'>('all')
  const [data, setData] = useState<ValveUpdateList | null>(null)
  const [latest, setLatest] = useState<ValveUpdate | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [health, setHealth] = useState<ValveHealth | null>(null)
  const [page, setPage] = useState(1)

  useEffect(() => {
    const controller = new AbortController()
    api.valveUpdates({
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
      impactLevel: impact === 'all' ? undefined : impact,
      source: source === 'all' ? undefined : source,
    }, controller.signal)
      .then(setData)
      .catch((reason) => { if (!controller.signal.aborted) setError(formatError(reason)) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    api.valveLatest().then(setLatest).catch(() => setLatest(null))
    api.valveHealth().then(setHealth).catch(() => setHealth(null))
    return () => controller.abort()
  }, [impact, source, page, refreshKey])

  const highTotal = data ? data.items.filter((item) => item.impact_level === 'high').length : null
  // 列表按 fetched_at DESC 排序，首条即全库最近一次采集落库时间；
  // 不用 /latest（它语义是"最新高影响"，抓取时间可能是旧的）
  const latestFetched = data?.items[0]?.fetched_at ?? null

  const resetAndReload = () => { setLoading(true); setError(''); setPage(1) }

  if (APP_SHELL) {
    return <section className="flex w-full flex-col gap-4" aria-labelledby="valve-title">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-primary">
            <Radio className="size-3.5" />
            <span className="text-[11px] font-medium tracking-wider">VALVE RADAR</span>
          </div>
          <h1 id="valve-title" className="mt-1.5 text-[28px] leading-[34px] font-semibold tracking-[-0.6px]">V社动向</h1>
          <p className="mt-1 text-[13px] leading-5 text-muted-foreground">官方公告与社区动态的 AI 影响研判。</p>
          {health && (
            <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
              <span className={cn('inline-block size-1.5 rounded-full', health.status === 'ok' ? 'bg-emerald-400' : health.status === 'stale' ? 'bg-amber-400' : 'bg-muted-foreground')} />
              <span>采集{health.status === 'ok' ? '正常' : health.status === 'stale' ? '可能延迟' : '状态未知'}</span>
              <span>· {formatTime(health.last_checked_at)}</span>
              {health.pending_notify > 0 && <span>· 待推送 {health.pending_notify}</span>}
            </p>
          )}
        </div>
        <button type="button" aria-label="重新加载" disabled={loading} onClick={() => { setLoading(true); setError(''); setRefreshKey((value) => value + 1) }}
          className="mt-1 inline-flex size-9 shrink-0 items-center justify-center rounded-[10px] border border-border bg-surface-elevated disabled:opacity-60">
          <RefreshCw className={cn('size-4', loading && 'animate-spin')} />
        </button>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <AppStat label="最新动向" value={latest ? truncate(latest.title, 16) : '尚未采集'} icon={<Radio />} />
        <AppStat label="高影响（本页）" value={highTotal ?? '—'} icon={<ShieldAlert />} warning={(highTotal ?? 0) > 0} />
        <AppStat label="本页条数" value={data?.count ?? '—'} icon={<Database />} />
        <AppStat label="最新公告" value={formatTime(latestFetched)} icon={<Clock3 />} />
      </div>

      <div role="tablist" aria-label="影响等级" className="grid grid-cols-4 gap-1 rounded-2xl border border-border bg-surface p-1">
        {impactTabs.map((tab) => {
          const active = impact === tab.value
          return <button key={tab.value} type="button" role="tab" aria-selected={active}
            onClick={() => { resetAndReload(); setImpact(tab.value) }}
            className={cn('h-8 rounded-[9px] text-[12px] transition-colors', active ? 'border border-border bg-surface-elevated font-semibold text-foreground' : 'text-muted-foreground')}>
            {tab.label}
          </button>
        })}
      </div>

      <div className="flex gap-2 overflow-x-auto pb-1">
        {sourceTabs.map((tab) => {
          const active = source === tab.value
          return <button key={tab.value} type="button"
            onClick={() => { resetAndReload(); setSource(tab.value) }}
            className={cn('shrink-0 rounded-full border px-3 py-1 text-[11px] transition-colors', active ? 'border-primary bg-primary/10 text-primary' : 'border-border bg-surface text-muted-foreground')}>
            {tab.label}
          </button>
        })}
      </div>

      {error && <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/5 p-3 text-xs text-destructive">{error}</div>}
      {loading && <div className="grid gap-3">{Array.from({ length: 3 }, (_, index) => <Skeleton key={index} className="h-64 rounded-2xl" />)}</div>}
      {!loading && !error && !data?.items.length && <div className="rounded-2xl border border-border bg-surface p-8 text-center"><Radio className="mx-auto mb-3 size-8 text-muted-foreground" /><h2 className="text-sm font-medium">暂无符合条件的动向</h2><p className="mt-1 text-xs text-muted-foreground">后台采集开启并完成首次采集后，动向会出现在这里。</p></div>}
      {!loading && !!data?.items.length && <div className="grid gap-3">{data.items.map((item) => <ValveCard key={item.id} item={item} />)}</div>}
      {!loading && !!data && data.count > PAGE_SIZE && <Pager offset={data.offset} count={data.count} page={page} onPrev={() => { setLoading(true); setPage((value) => value - 1) }} onNext={() => { setLoading(true); setPage((value) => value + 1) }} />}
    </section>
  }

  return <section className={cn('mx-auto w-full max-w-7xl', APP_SHELL ? 'space-y-3' : 'space-y-4')} aria-labelledby="valve-title">
    <div className="overflow-hidden border border-border bg-surface">
      <div className="border-b border-border bg-[radial-gradient(circle_at_top_right,hsl(var(--primary)/0.13),transparent_42%)] px-4 py-5 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="mb-2 flex items-center gap-2 text-xs font-medium text-primary"><Radio className="size-4" />VALVE RADAR / 官方动向雷达</div>
            <h1 id="valve-title" className="text-xl font-semibold tracking-tight sm:text-2xl">V社动向</h1>
            <p className="mt-1 max-w-2xl text-xs leading-5 text-muted-foreground">Valve 官方公告与社区动态的 AI 市场影响研判，仅供参考，不构成投资建议。</p>
            {health && (
              <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
                <span className={cn('inline-block size-1.5 rounded-full', health.status === 'ok' ? 'bg-emerald-400' : health.status === 'stale' ? 'bg-amber-400' : 'bg-muted-foreground')} />
                <span>采集{health.status === 'ok' ? '正常' : health.status === 'stale' ? '可能延迟' : '状态未知'}</span>
                <span>· 最近检查 {formatTime(health.last_checked_at)}</span>
                <span>· 本次抓取 {health.fetched} 条 / 新增 {health.inserted} 条</span>
                {health.pending_notify > 0 && <span>· 待推送 {health.pending_notify} 条</span>}
                {!health.email_configured && <span>· 邮件未配置</span>}
              </p>
            )}
          </div>
          <Button variant="outline" size="sm" disabled={loading} onClick={() => { setLoading(true); setError(''); setRefreshKey((value) => value + 1) }}><RefreshCw className={cn(loading && 'animate-spin')} />重新加载</Button>
        </div>
      </div>
      <div className="grid grid-cols-2 divide-x divide-border border-b border-border sm:grid-cols-4">
        <Stat label="最新动向" value={latest ? truncate(latest.title, 18) : '尚未采集'} icon={<Radio />} />
        <Stat label="高影响（本页）" value={highTotal ?? '—'} icon={<ShieldAlert />} warning={(highTotal ?? 0) > 0} />
        <Stat label="本页条数" value={data?.count ?? '—'} icon={<Database />} />
        <Stat label="最新公告" value={formatTime(latestFetched)} icon={<Clock3 />} />
      </div>
      <div className="flex flex-col gap-3 p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex gap-1 overflow-x-auto">
          {impactTabs.map((tab) => <Button key={tab.value} size="sm" variant={impact === tab.value ? 'secondary' : 'ghost'} onClick={() => { resetAndReload(); setImpact(tab.value) }}>{tab.label}</Button>)}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {sourceTabs.map((tab) => <Button key={tab.value} size="sm" variant={source === tab.value ? 'secondary' : 'outline'} onClick={() => { resetAndReload(); setSource(tab.value) }}>{tab.label}</Button>)}
        </div>
      </div>
    </div>

    {error && <div role="alert" className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">{error}</div>}
    {loading && <div className={cn('grid gap-3', !APP_SHELL && 'md:grid-cols-2 xl:grid-cols-3')}>{Array.from({ length: 6 }, (_, index) => <Skeleton key={index} className="h-64" />)}</div>}
    {!loading && !error && !data?.items.length && <div className="border border-dashed border-border p-12 text-center"><Radio className="mx-auto mb-3 size-8 text-muted-foreground" /><h2 className="text-sm font-medium">暂无符合条件的动向</h2><p className="mt-1 text-xs text-muted-foreground">后台采集开启（ENABLE_VALVE_MONITOR）并完成首次采集后，动向会出现在这里。</p></div>}
    {!loading && !!data?.items.length && <div className={cn('grid gap-3', !APP_SHELL && 'md:grid-cols-2 xl:grid-cols-3')}>{data.items.map((item) => <ValveCard key={item.id} item={item} />)}</div>}
    {!loading && !!data && data.count > PAGE_SIZE && <Pager
      offset={data.offset}
      count={data.count}
      page={page}
      onPrev={() => { setLoading(true); setPage((value) => value - 1) }}
      onNext={() => { setLoading(true); setPage((value) => value + 1) }}
    />}
  </section>
}

function ValveCard({ item }: { item: ValveUpdate }) {
  const fallback = !!item.ai_analysis?.startsWith(FALLBACK_MARKER)
  const analysisText = stripMarker(item.ai_analysis, fallback)
  const analysisLong = analysisText.length > 120
  const summaryLong = item.summary.length > 150
  const [expanded, setExpanded] = useState(false)
  return <Card className={cn('overflow-hidden bg-surface/90', APP_SHELL ? 'rounded-2xl' : 'rounded-none')}>
    <CardHeader className="gap-3 border-b border-border pb-3">
      <div className="flex items-start gap-3">
        <ImpactBadge level={item.impact_level} />
        <div className="min-w-0 flex-1">
          <CardTitle className="line-clamp-2 text-sm leading-5">
            {item.url
              ? <a href={item.url} target="_blank" rel="noreferrer noopener" className="hover:text-primary">{item.title}</a>
              : item.title}
          </CardTitle>
          <div className="mt-2 flex flex-wrap items-center gap-1 text-[10px] text-muted-foreground">
            <span>{sourceLabel(item.source)}</span>
            <span aria-hidden>·</span>
            <span>{formatTime(item.published_at ?? item.fetched_at)}</span>
          </div>
        </div>
        {item.score != null && <Score value={item.score} />}
      </div>
    </CardHeader>
    <CardContent className="space-y-3 pt-4">
      {item.summary && (
        summaryLong && !expanded
          ? <p className="line-clamp-3 text-xs leading-5 text-muted-foreground">{item.summary}</p>
          : <p className="whitespace-pre-line text-xs leading-5 text-muted-foreground">{item.summary}</p>
      )}
      <div className={cn('border border-border/60 bg-muted/60 p-3', APP_SHELL ? 'rounded-xl' : 'rounded-none')}>
        <div className="mb-1 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1 text-[10px] font-medium text-muted-foreground"><Sparkles className="size-3" />{fallback ? '规则研判（AI 暂不可用）' : 'AI 研判'}</div>
          {fallback && <Badge variant="outline" className="text-[10px]">规则研判</Badge>}
        </div>
        <p className={cn('text-xs leading-5 whitespace-pre-line', !expanded && 'line-clamp-4')}>{analysisText}</p>
        {analysisLong && (
          <button type="button" aria-expanded={expanded}
            className="mt-2 inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
            onClick={() => setExpanded((value) => !value)}>
            {expanded ? '收起' : '展开全文'}
            <ChevronDown className={cn('size-3 transition-transform duration-200', expanded && 'rotate-180')} />
          </button>
        )}
      </div>
      {!!item.tags.length && <div className="flex flex-wrap gap-1">{item.tags.slice(0, 4).map((tag) => <Badge key={tag} variant="outline">{tag}</Badge>)}</div>}
      {item.url && <div className="flex justify-end"><a href={item.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">查看原文<ExternalLink className="size-3" /></a></div>}
    </CardContent>
  </Card>
}

function AppStat({ label, value, icon, warning = false }: { label: string; value: string | number; icon: React.ReactNode; warning?: boolean }) {
  return <div className="flex flex-col gap-1 rounded-2xl border border-border bg-surface p-3.5">
    <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground"><span className="[&>svg]:size-3">{icon}</span>{label}</div>
    <div className={cn('truncate text-[15px] leading-6 font-semibold tabular-nums', warning && 'text-warning')}>{value}</div>
  </div>
}

function Stat({ label, value, icon, warning = false }: { label: string; value: string | number; icon: React.ReactNode; warning?: boolean }) {
  return <div className="px-4 py-3">
    <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground"><span className="[&>svg]:size-3">{icon}</span>{label}</div>
    <div className={cn('mt-1 truncate text-sm font-semibold tabular-nums', warning && 'text-warning')}>{value}</div>
  </div>
}

function Score({ value }: { value: number }) {
  return <div className={cn('flex size-11 shrink-0 flex-col items-center justify-center border text-sm font-bold tabular-nums', APP_SHELL && 'rounded-xl',
    value >= 70 ? 'border-positive/40 bg-positive/10 text-positive'
      : value >= 50 ? 'border-primary/40 bg-primary/10 text-primary'
        : 'border-border bg-muted text-muted-foreground')}>
    <span>{value}</span><span className="text-[8px] font-normal">影响分</span>
  </div>
}

function ImpactBadge({ level }: { level: ValveImpact | null }) {
  const resolved: ValveImpact = level ?? 'none'
  const variant = resolved === 'high' ? 'destructive' : resolved === 'medium' ? 'secondary' : 'outline'
  return <Badge variant={variant} className="shrink-0">{impactLabel[resolved]}</Badge>
}

function Pager({ offset, count, page, onPrev, onNext }: { offset: number; count: number; page: number; onPrev: () => void; onNext: () => void }) {
  const totalPages = Math.ceil(count / PAGE_SIZE)
  return <div className={cn('flex items-center justify-center gap-3 border border-border bg-surface p-3', APP_SHELL && 'rounded-2xl')}>
    <Button size="sm" variant="outline" disabled={page <= 1} onClick={onPrev}>上一页</Button>
    <span className="text-xs text-muted-foreground">第 {page} / {totalPages} 页，共 {count} 项</span>
    <Button size="sm" variant="outline" disabled={offset + PAGE_SIZE >= count} onClick={onNext}>下一页</Button>
  </div>
}

function sourceLabel(source: ValveSource): string {
  return sourceTabs.find((tab) => tab.value === source)?.label ?? source
}

function truncate(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max)}…` : value
}

function stripMarker(text: string | null, fallback: boolean): string {
  if (!text) return '暂无研判内容'
  return fallback ? text.slice(FALLBACK_MARKER.length).replace(/^[，,、\s]+/, '') : text
}

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const normalized = value.includes('T') ? value : `${value.replace(' ', 'T')}Z`
  const date = new Date(normalized.endsWith('Z') || normalized.includes('+') ? normalized : `${normalized}Z`)
  if (Number.isNaN(date.getTime())) return value.slice(0, 16)
  return date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
