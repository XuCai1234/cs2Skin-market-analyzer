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

Chart.register(...registerables)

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

function prepareTrend(points: TrendPoint[], days: number) {
  const useHourly = days <= 90 && points.some((point) =>
    String(point.source || '').endsWith(':hourly'))
  const pointMap: Record<string, DisplayPoint> = {}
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
    const isLive = !String(point.source || '').startsWith('steamdt_kline')
    const previousIsLive = previous ? !previous.source.startsWith('steamdt_kline') : false
    if (!previous || (isLive && !previousIsLive) ||
      (isLive === previousIsLive && timestamp > previous.timestamp)) {
      const parsedListingCount = point.listing_count == null ? Number.NaN : Number(point.listing_count)
      pointMap[key] = {
        price,
        listingCount: Number.isFinite(parsedListingCount) && parsedListingCount >= 0
          ? Math.round(parsedListingCount)
          : null,
        source: point.source || '',
        timestamp,
      }
    }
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
  return {
    keys,
    pointMap,
    selectedCount,
    useHourly,
    labels: keys.map((key) => useHourly ? `${key}:00` : key),
    listingCounts: keys.map((key) => pointMap[key]?.listingCount ?? null),
    listingSnapshotCount: keys.filter((key) => pointMap[key]?.listingCount != null).length,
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

function syncText(sync?: HistorySync | null) {
  if (!sync) return ''
  if (sync.status === 'queued') return '在售价 / 在售数量历史同步已排队，正在等待处理。'
  if (sync.status === 'running') {
    return sync.expected_points == null
      ? '正在获取在售价和在售数量历史…'
      : `双历史同步中：已写入 ${sync.inserted_points || 0} / ${sync.expected_points} 条。`
  }
  if (sync.status === 'completed') {
    return `双历史同步完成：数据源返回 ${sync.expected_points || 0} 条，当前可用 ${sync.available_days || 0} 个交易日。`
  }
  return '在售价 / 在售数量历史同步失败。'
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
        label: index === 0 ? '在售数量' : '',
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
    const highest = Math.max(...Object.values(trend.pointMap).map((item) => item.price))
    const decimals = highest < 1 ? 2 : highest < 100 ? 1 : 0

    chartRef.current = new Chart<'line' | 'bar', (number | null)[], string>(canvas, {
      type: 'line',
      data: { labels: trend.labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { intersect: false, mode: 'index' },
        plugins: {
          legend: {
            display: true,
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
              maxTicksLimit: 10,
              callback: (value) => {
                const label = trend.labels[Number(value)] || ''
                return label.slice(5, 10)
              },
            },
            grid: { color: borderColor },
          },
          y: {
            ticks: {
              color: mutedColor,
              callback: (value) => `¥${Number(value).toFixed(decimals)}`,
            },
            grid: { color: borderColor },
          },
          listingCount: {
            display: hasListingCount,
            position: 'right',
            beginAtZero: true,
            ticks: {
              color: listingColor,
              precision: 0,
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

  return (
    <section aria-labelledby="trend-chart-title" className="min-w-0 border border-border bg-surface">
      <div className="flex flex-col gap-3 border-b border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <TrendingUp className="size-4 text-primary" />
            <h2 id="trend-chart-title" className="text-sm font-semibold">价格趋势</h2>
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            {range} {'\u65e5\u7a97\u53e3'} · {'\u5f53\u524d'} {trend.selectedCount} {trend.useHourly ? '\u4e2a\u5c0f\u65f6\u70b9' : '\u4e2a\u4ea4\u6613\u65e5'} ·
            {hasListingCount
              ? ` \u5728\u552e\u6570\u91cf\u4f7f\u7528\u53f3\u8f74\uff08${trend.listingSnapshotCount} \u4e2a\u771f\u5b9e\u5feb\u7167\uff09`
              : ' \u6682\u65e0\u5386\u5728\u552e\u6570\u91cf\u5feb\u7167'}
          </p>
        </div>
        <Tabs value={String(range)} onValueChange={(value) => setRange(Number(value) as TrendRange)}>
          <TabsList>
            {([[30, '30日'], [90, '90日'], [180, '半年'], [365, '一年']] as const).map(([days, label]) => (
              <TabsTrigger key={days} value={String(days)}>{label}</TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      </div>
      <div className="space-y-3 p-4">
        {syncText(sync) && (
          <Alert variant={sync?.status === 'failed' ? 'destructive' : 'default'}>
            {sync?.status === 'failed' ? <AlertCircle /> : <RefreshCw className={sync?.status === 'running' ? 'animate-spin' : ''} />}
            <AlertTitle>在售价 / 在售数量历史同步</AlertTitle>
            <AlertDescription>{syncText(sync)}</AlertDescription>
            {sync?.status === 'failed' && (
              <Button variant="outline" size="sm" className="mt-2" onClick={onRetrySync}>重试同步</Button>
            )}
          </Alert>
        )}
        <div className="h-72 min-w-0 w-full sm:h-96 lg:h-[430px]">
          <canvas ref={canvasRef} />
        </div>
      </div>
    </section>
  )
}
