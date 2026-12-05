import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, RefreshCw, TrendingUp } from 'lucide-react'
import {
  Chart,
  registerables,
  type ChartDataset,
} from 'chart.js'
import type { HistorySync, TrendPoint } from '@/api/types'
import type { TrendRange } from '@/preferences'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { APP_SHELL } from '@/lib/env'

Chart.register(...registerables)

const IS_APP = APP_SHELL

const MAX_PRICE_GAP_DAYS = 7
const MAX_LISTING_GAP_DAYS = 1

interface Props {
  points: TrendPoint[]
  sync?: HistorySync | null
  onRetrySync: () => void
  defaultRange: TrendRange
  showListingCount: boolean
}

interface DisplayPoint {
  price: number
  listingCount: number | null
  source: string
  timestamp: string
}

/** 取最接近目标值、且不小于目标值的「整齐」步长，让 Y 轴按价格量级自适应 */
function niceStep(raw: number, candidates: number[]): number {
  if (!Number.isFinite(raw) || raw <= 0) return candidates[0]
  const found = candidates.find((candidate) => candidate >= raw)
  return found ?? candidates[candidates.length - 1]
}

function priceSourcePriority(source: string): number {
  if (source.startsWith('steamdt_web_trend')) return 3
  if (source.startsWith('steamdt_kline')) return 2
  return 1
}

/** 本机快照：source 形如 steamdt:buff / steamdt:youpin，值已经是全平台合计数。 */
function isSnapshotListingSource(source: string): boolean {
  return source === 'steamdt' || source.startsWith('steamdt:')
}

/** 同一个数据源的日线与小时线属于同一条序列，可以一起画。 */
function seriesKey(source: string): string {
  const hourlySuffix = ':hourly'
  return source.endsWith(hourlySuffix) ? source.slice(0, -hourlySuffix.length) : source
}

function prepareTrend(points: TrendPoint[], days: number) {
  const useHourly = days <= 90 && points.some((point) =>
    String(point.source || '').endsWith(':hourly'))
  const pointMap: Record<string, DisplayPoint> = {}
  const listingBySeries: Record<string, { count: number; timestamp: string }> = {}
  const listingLatest: Record<string, { count: number; timestamp: string }> = {}
  const listingSeries = new Set<string>()
  // 本机快照的挂单数按「每个时间点取最新一条」保存：同一秒只有一个平台行，
  // 不同平台的行各自都带全平台合计，相加会翻倍。
  const snapshotByKey: Record<string, { count: number; timestamp: string }> = {}
  points
    .filter((point) => useHourly
      ? String(point.source || '').endsWith(':hourly')
      : !String(point.source || '').endsWith(':hourly'))
    .forEach((point) => {
    const price = point.price_value || Number(point.price) || 0
    const timestamp = String(point.localDate || '').replace('T', ' ')
    const key = timestamp.slice(0, useHourly ? 13 : 10)
    if (!key || price <= 0) return
    const previous = pointMap[key]
    const source = point.source || ''
    const priority = priceSourcePriority(source)
    const previousPriority = previous ? priceSourcePriority(previous.source) : 0
    if (!previous || priority > previousPriority ||
      (priority === previousPriority && timestamp > previous.timestamp)) {
      pointMap[key] = {
        price,
        listingCount: null,
        source,
        timestamp,
      }
    }
    const parsedListingCount = point.listing_count == null ? Number.NaN : Number(point.listing_count)
    if (Number.isFinite(parsedListingCount) && parsedListingCount >= 0) {
      const candidate = { count: Math.round(parsedListingCount), timestamp }
      const series = seriesKey(source)
      const seriesListingKey = `${key}|${series}`
      listingSeries.add(series)
      if (!listingBySeries[seriesListingKey] || timestamp > listingBySeries[seriesListingKey].timestamp) {
        listingBySeries[seriesListingKey] = candidate
      }
      if (!listingLatest[key] || timestamp > listingLatest[key].timestamp) {
        listingLatest[key] = candidate
      }
      if (isSnapshotListingSource(source) &&
        (!snapshotByKey[key] || timestamp > snapshotByKey[key].timestamp)) {
        snapshotByKey[key] = candidate
      }
    }
  })

  // 同步历史（steamdt_web_trend）同时提供价格与全平台在售数量。窗口里一旦存在
  // 这条口径，在售数量就只能与价格同序列取：本机快照的挂单数是单平台口径，接到
  // 全平台同步线上就是假断崖。只有纯 K 线类老数据才回退到最新快照，保证不空线。
  const hasSynchronizedListing = Array.from(listingSeries).some((series) =>
    series.startsWith('steamdt_web_trend'))

  Object.keys(pointMap).forEach((key) => {
    const seriesListing = listingBySeries[`${key}|${seriesKey(pointMap[key].source)}`]
    const fallback = hasSynchronizedListing ? undefined : listingLatest[key]
    pointMap[key].listingCount = (seriesListing ?? fallback)?.count ?? null
  })

  const availableKeys = Object.keys(pointMap).sort()
  if (!availableKeys.length) return null
  const latestKey = availableKeys.at(-1)!
  const latest = new Date(`${latestKey.replace(' ', 'T')}${useHourly ? ':00:00Z' : 'T00:00:00Z'}`)
  const cutoff = new Date(latest)
  cutoff.setUTCDate(cutoff.getUTCDate() - days)
  if (!useHourly) cutoff.setUTCDate(cutoff.getUTCDate() + 1)
  const formatKey = (date: Date) => date.toISOString()
    .slice(0, useHourly ? 13 : 10)
    .replace('T', ' ')
  const cutoffKey = formatKey(cutoff)
  const selectedCount = availableKeys.filter((key) => key >= cutoffKey).length
  const keys: string[] = []
  const cursor = new Date(cutoff)
  while (cursor.getTime() <= latest.getTime()) {
    keys.push(formatKey(cursor))
    if (useHourly) cursor.setUTCHours(cursor.getUTCHours() + 1)
    else cursor.setUTCDate(cursor.getUTCDate() + 1)
  }
  // 快照口径只补「同步线没覆盖」的位置：两条线同屏但不拼接，避免出现假断崖。
  const snapshotListingCounts = keys.map((key) => {
    if (pointMap[key]?.listingCount != null) return null
    return snapshotByKey[key]?.count ?? null
  })
  return {
    keys,
    pointMap,
    selectedCount,
    useHourly,
    labels: keys.map((key) => useHourly ? `${key}:00` : key),
    listingCounts: keys.map((key) => pointMap[key]?.listingCount ?? null),
    listingSnapshotCount: keys.filter((key) => pointMap[key]?.listingCount != null).length,
    snapshotListingCounts,
    snapshotListingCount: snapshotListingCounts.filter((count) => count != null).length,
  }
}

function contiguousSegments(
  dates: string[],
  hasValue: (date: string) => boolean,
  maxGapDays: number,
) {
  const segments: number[][] = []
  let current: number[] = []
  let previous: number | null = null
  dates.forEach((date, index) => {
    if (!hasValue(date)) return
    if (previous != null && index - previous > maxGapDays) {
      segments.push(current)
      current = []
    }
    current.push(index)
    previous = index
  })
  if (current.length) segments.push(current)
  return segments
}

function syncTimeLabel(raw?: string | null) {
  const text = String(raw || '').replace('T', ' ')
  return text.length >= 16 ? text.slice(5, 16) : ''
}

function syncText(sync?: HistorySync | null, listingSnapshots = 0) {
  if (!sync) return ''
  if (sync.status === 'queued') return '价格历史同步已排队，正在等待处理。'
  if (sync.status === 'running') {
    return sync.expected_points == null
      ? '正在获取价格历史；在售数量按数据源实际提供的快照显示…'
      : `价格历史同步中：已写入 ${sync.inserted_points || 0} / ${sync.expected_points} 条。`
  }
  if (sync.status === 'completed') {
    const at = syncTimeLabel(sync.last_synced_at)
    const snapshotAt = syncTimeLabel(sync.snapshot_listing_at)
    // 退化是「这次同步只拿到价格」，过期是「数据旧了」；两种提示不能混用。
    if (sync.source === 'kline') {
      return snapshotAt
        ? `全平台同步暂不可用：在售数量已由本机快照接续（截至 ${snapshotAt}），系统会继续自动重试。`
        : '历史在售数量还没补齐：这次只同步到价格曲线，系统会在冷却后自动重试。'
    }
    if (sync.stale) {
      if (snapshotAt) {
        return `同步历史截至 ${at || '较早时间'} 已过期；在售数量已由本机快照接续（截至 ${snapshotAt}）。`
      }
      return at
        ? `历史数据截至 ${at}，已经过期；打开页面会自动补齐。`
        : '历史数据已经过期，打开页面会自动补齐。'
    }
    return at
      ? `价格历史同步完成（截至 ${at}）：当前窗口有 ${listingSnapshots} 个在售数量快照，缺失日期不补线。`
      : `价格历史同步完成：当前窗口有 ${listingSnapshots} 个在售数量快照，缺失日期不补线。`
  }
  return '价格历史同步失败。'
}

export function TrendChart({ points, sync, onRetrySync, defaultRange, showListingCount }: Props) {
  const [range, setRange] = useState<TrendRange>(defaultRange)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const chartRef = useRef<Chart<'line' | 'bar', (number | null)[], string> | null>(null)
  const trend = useMemo(() => prepareTrend(points, range), [points, range])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !trend) return
    chartRef.current?.destroy()
    const context = canvas.getContext('2d')
    if (!context) return

    const styles = getComputedStyle(document.documentElement)
    const priceColor = '#f07a13'
    const listingColor = '#5aa2ff'
    const mutedColor = styles.getPropertyValue('--muted-foreground').trim()
    const borderColor = styles.getPropertyValue('--border').trim()
    const cardColor = styles.getPropertyValue('--surface-elevated').trim()
    const foregroundColor = styles.getPropertyValue('--foreground').trim()

    const gradient = context.createLinearGradient(0, 0, 0, 340)
    gradient.addColorStop(0, 'rgba(240, 122, 19, 0.2)')
    gradient.addColorStop(0.6, 'rgba(240, 122, 19, 0.05)')
    gradient.addColorStop(1, 'transparent')

    const priceSegments = contiguousSegments(
      trend.keys,
      (key) => Boolean(trend.pointMap[key]),
      trend.useHourly ? MAX_PRICE_GAP_DAYS * 24 : MAX_PRICE_GAP_DAYS,
    )

    const datasets: ChartDataset<'line' | 'bar', (number | null)[]>[] =
      priceSegments.map((indices, index) => ({
        type: 'line',
        label: index === 0 ? '在售价' : '',
        data: trend.keys.map((key, keyIndex) =>
          indices.includes(keyIndex) ? trend.pointMap[key].price : null),
        borderColor: priceColor,
        backgroundColor: gradient,
        fill: index === 0,
        tension: 0.35,
        pointRadius: indices.length === 1 ? 3 : 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: priceColor,
        pointHoverBorderColor: cardColor,
        borderWidth: 1.5,
        spanGaps: true,
      }))

    const hasListingCount = showListingCount && trend.listingCounts.some((count) => count != null)
    if (hasListingCount) {
      const listingSegments = contiguousSegments(
        trend.keys,
        (key) => trend.pointMap[key]?.listingCount != null,
        trend.useHourly ? MAX_LISTING_GAP_DAYS * 24 : MAX_LISTING_GAP_DAYS,
      )
      listingSegments.forEach((indices, index) => datasets.push({
        type: 'line',
        label: index === 0 ? '在售数量（全平台同步）' : '',
        data: trend.keys.map((key, keyIndex) =>
          indices.includes(keyIndex) ? trend.pointMap[key].listingCount : null),
        yAxisID: 'listingCount',
        borderColor: listingColor,
        backgroundColor: 'rgba(90, 162, 255, 0.12)',
        tension: 0.28,
        pointRadius: indices.length === 1 ? 3 : 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: listingColor,
        pointHoverBorderColor: cardColor,
        borderWidth: 1.5,
        spanGaps: false,
      }))
    }
    const snapshotKeys = new Set(trend.keys.filter((_, index) => trend.snapshotListingCounts[index] != null))
    if (showListingCount && snapshotKeys.size) {
      const snapshotSegments = contiguousSegments(
        trend.keys,
        (key) => snapshotKeys.has(key),
        trend.useHourly ? MAX_LISTING_GAP_DAYS * 24 : MAX_LISTING_GAP_DAYS,
      )
      snapshotSegments.forEach((indices, index) => datasets.push({
        type: 'line',
        label: index === 0 ? '在售数量（本机快照合计）' : '',
        data: trend.keys.map((_, keyIndex) =>
          indices.includes(keyIndex) ? trend.snapshotListingCounts[keyIndex] : null),
        yAxisID: 'listingCount',
        borderColor: '#8fb8e8',
        backgroundColor: 'rgba(143, 184, 232, 0.10)',
        borderDash: [5, 3],
        tension: 0.28,
        pointRadius: 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: '#8fb8e8',
        pointHoverBorderColor: cardColor,
        borderWidth: 1.2,
        spanGaps: false,
      }))
    }
    const priceValues = Object.values(trend.pointMap).map((item) => item.price).filter((value) => value > 0)
    const priceLow = Math.min(...priceValues)
    const priceHigh = Math.max(...priceValues)
    const priceStep = niceStep((priceHigh - priceLow) / 4, [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000])
    const priceMin = Math.floor(priceLow / priceStep) * priceStep
    const priceMax = Math.ceil(priceHigh / priceStep) * priceStep
    const decimals = priceStep < 1 ? (priceStep < 0.1 ? 2 : 1) : 0

    const listingValues = [
      ...trend.listingCounts.filter((value): value is number => value != null),
      ...trend.snapshotListingCounts.filter((value): value is number => value != null),
    ]
    const listingHigh = listingValues.length ? Math.max(...listingValues) : 0
    const listingStep = listingHigh > 0
      ? niceStep(listingHigh / 4, [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000])
      : 1

    chartRef.current = new Chart<'line' | 'bar', (number | null)[], string>(canvas, {
      type: 'line',
      data: { labels: trend.labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { intersect: false, mode: 'index' },
        plugins: {
          legend: {
            display: !IS_APP,
            align: 'start',
            labels: {
              color: mutedColor,
              usePointStyle: true,
              boxWidth: 8,
              boxHeight: 8,
              filter: (item) => Boolean(item.text),
            },
          },
          tooltip: {
            backgroundColor: cardColor,
            titleColor: foregroundColor,
            bodyColor: foregroundColor,
            borderColor,
            borderWidth: 1,
            callbacks: {
              title: (items) => items[0]?.label || '',
              label: (tooltip) => tooltip.dataset.yAxisID === 'listingCount'
                ? `在售数量  ${Math.round(Number(tooltip.parsed.y || 0)).toLocaleString()}`
                : `在售价  ¥${Number(tooltip.parsed.y || 0).toFixed(2)}`,
            },
          },
        },
        scales: {
          x: {
            ticks: {
              color: mutedColor,
              maxTicksLimit: IS_APP ? 5 : 10,
              callback: (value) => {
                const label = trend.labels[Number(value)] || ''
                return label.slice(5, 10)
              },
            },
            grid: { color: borderColor },
          },
          y: {
            min: priceMin,
            max: priceMax,
            ticks: {
              color: mutedColor,
              stepSize: priceStep,
              maxTicksLimit: 6,
              callback: (value) => `¥${Number(value).toFixed(decimals)}`,
            },
            grid: { color: IS_APP ? 'rgba(255,255,255,0.05)' : borderColor },
          },
          listingCount: {
            display: hasListingCount || (showListingCount && trend.snapshotListingCount > 0),
            position: 'right',
            beginAtZero: true,
            suggestedMax: listingStep * Math.max(1, Math.ceil(listingHigh / listingStep)),
            ticks: {
              color: listingColor,
              stepSize: listingStep,
              precision: 0,
              maxTicksLimit: 6,
              callback: (value) => Number(value).toLocaleString(),
            },
            grid: { drawOnChartArea: false },
          },
        },
      },
    })
    return () => {
      chartRef.current?.destroy()
      chartRef.current = null
    }
  }, [trend, showListingCount])

  if (!trend) return null
  const hasListingCount = showListingCount && trend.listingCounts.some((count) => count != null)
  const hasAnyListing = hasListingCount || (showListingCount && trend.snapshotListingCount > 0)
  const cutoffLabel = String(trend.labels.at(-1) ?? '').slice(5)

  return (
    <section aria-labelledby="trend-chart-title" className={IS_APP ? 'min-w-0 rounded-2xl border border-border bg-surface' : 'min-w-0 border border-border bg-surface'}>
      <div className="flex flex-col gap-3 border-b border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <TrendingUp className="size-4 text-primary" />
            <h2 id="trend-chart-title" className="text-sm font-semibold">价格趋势</h2>
          </div>
          {!IS_APP && <p className="mt-1 text-[11px] text-muted-foreground">
            {range} {'\u65e5\u7a97\u53e3'} · {'\u5f53\u524d'} {trend.selectedCount} {trend.useHourly ? '\u4e2a\u5c0f\u65f6\u70b9' : '\u4e2a\u4ea4\u6613\u65e5'} · {'\u6570\u636e\u622a\u81f3'} {cutoffLabel} ·
            {hasAnyListing
              ? ` 在售数量使用右轴（全平台同步 ${trend.listingSnapshotCount} 点 · 本机快照 ${trend.snapshotListingCount} 点）`
              : ' 暂无历史在售数量快照'}
          </p>}
          {IS_APP && (
            <p className="mt-1 text-[10px] text-muted-foreground">
              数据截至 {cutoffLabel} · 共 {trend.selectedCount} 个{trend.useHourly ? '小时点' : '交易日'}
            </p>
          )}
        </div>
        <Tabs value={String(range)} onValueChange={(value) => setRange(Number(value) as TrendRange)}>
          <TabsList>
            {([[30, '30日'], [90, '90日'], [180, '半年'], [365, '一年']] as const).map(([days, label]) => (
              <TabsTrigger key={days} value={String(days)} className={IS_APP ? 'px-2 text-[11px]' : undefined}>{label}</TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      </div>
      <div className="space-y-3 p-4">
        {IS_APP && syncText(sync, trend.listingSnapshotCount) && (
          <p className="line-clamp-2 rounded-xl bg-muted/40 px-3 py-2 text-[10px] leading-4 text-muted-foreground">
            {syncText(sync, trend.listingSnapshotCount)}
          </p>
        )}
        {!IS_APP && syncText(sync, trend.listingSnapshotCount) && (
          <Alert variant={sync?.status === 'failed' ? 'destructive' : 'default'}>
            {sync?.status === 'failed' ? <AlertCircle /> : <RefreshCw className={sync?.status === 'running' ? 'animate-spin' : ''} />}
            <AlertTitle>历史数据同步</AlertTitle>
            <AlertDescription title={sync?.degraded_reason || undefined}>{syncText(sync, trend.listingSnapshotCount)}</AlertDescription>
            {(sync?.status === 'failed'
              || (sync?.status === 'completed' && (sync?.source === 'kline' || sync?.stale))) && (
              <Button variant="outline" size="sm" className="mt-2" onClick={onRetrySync}>重试同步</Button>
            )}
          </Alert>
        )}
        <div className={IS_APP ? 'h-56 w-full' : 'h-72 min-w-0 w-full sm:h-96 lg:h-[430px]'}>
          <canvas ref={canvasRef} />
        </div>
      </div>
    </section>
  )
}
