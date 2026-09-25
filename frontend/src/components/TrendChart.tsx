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

interface DayPoint {
  price: number
  listingCount: number | null
  source: string
  timestamp: string
}

function prepareTrend(points: TrendPoint[], days: number) {
  const dayMap: Record<string, DayPoint> = {}
  points.forEach((point) => {
    const price = point.price_value || Number(point.price) || 0
    const key = String(point.localDate || '').slice(0, 10)
    if (!key || price <= 0) return
    const previous = dayMap[key]
    const isLive = !String(point.source || '').startsWith('steamdt_kline')
    const previousIsLive = previous ? !previous.source.startsWith('steamdt_kline') : false
    if (!previous || (isLive && !previousIsLive) ||
      (isLive === previousIsLive && point.localDate > previous.timestamp)) {
      const parsedListingCount = point.listing_count == null ? Number.NaN : Number(point.listing_count)
      dayMap[key] = {
        price,
        listingCount: Number.isFinite(parsedListingCount) && parsedListingCount >= 0
          ? Math.round(parsedListingCount)
          : null,
        source: point.source || '',
        timestamp: point.localDate,
      }
    }
  })

  const availableDates = Object.keys(dayMap).sort()
  if (!availableDates.length) return null
  const latestDate = availableDates.at(-1)!
  const cutoff = new Date(`${latestDate}T00:00:00Z`)
  cutoff.setUTCDate(cutoff.getUTCDate() - days + 1)
  const cutoffKey = cutoff.toISOString().slice(0, 10)
  const selectedCount = availableDates.filter((date) => date >= cutoffKey).length
  const dates: string[] = []
  const cursor = new Date(cutoff)
  const latestTime = new Date(`${latestDate}T00:00:00Z`).getTime()
  while (cursor.getTime() <= latestTime) {
    dates.push(cursor.toISOString().slice(0, 10))
    cursor.setUTCDate(cursor.getUTCDate() + 1)
  }
  return {
    dates,
    dayMap,
    selectedCount,
    labels: dates.map((date) => date.slice(5)),
    listingCounts: dates.map((date) => dayMap[date]?.listingCount ?? null),
    listingSnapshotCount: dates.filter((date) => dayMap[date]?.listingCount != null).length,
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
      trend.dates,
      (date) => Boolean(trend.dayMap[date]),
      MAX_PRICE_GAP_DAYS,
    )

    const datasets: ChartDataset<'line' | 'bar', (number | null)[]>[] =
      priceSegments.map((indices, index) => ({
        type: 'line',
        label: index === 0 ? '在售价' : '',
        data: trend.dates.map((date, dateIndex) =>
          indices.includes(dateIndex) ? trend.dayMap[date].price : null),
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
        trend.dates,
        (date) => trend.dayMap[date]?.listingCount != null,
        MAX_LISTING_GAP_DAYS,
      )
      listingSegments.forEach((indices, index) => datasets.push({
        type: 'line',
        label: index === 0 ? '在售数量' : '',
        data: trend.dates.map((date, dateIndex) =>
          indices.includes(dateIndex) ? trend.dayMap[date].listingCount : null),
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
    const highest = Math.max(...Object.values(trend.dayMap).map((item) => item.price))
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
              label: (tooltip) => tooltip.dataset.yAxisID === 'listingCount'
                ? `在售数量  ${Math.round(Number(tooltip.parsed.y || 0)).toLocaleString()}`
                : `在售价  ¥${Number(tooltip.parsed.y || 0).toFixed(2)}`,
            },
          },
        },
        scales: {
          x: {
            ticks: { color: mutedColor, maxTicksLimit: 10 },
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
            {range} {'\u65e5\u7a97\u53e3'} · {'\u5f53\u524d'} {trend.selectedCount} {'\u4e2a\u4ea4\u6613\u65e5'} ·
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
