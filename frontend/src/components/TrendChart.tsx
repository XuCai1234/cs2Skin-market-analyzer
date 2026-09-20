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

const MAX_CONNECTED_GAP_DAYS = 7

interface Props {
  points: TrendPoint[]
  sync?: HistorySync | null
  onRetrySync: () => void
  defaultRange: TrendRange
  showVolume: boolean
}

interface DayPoint {
  price: number
  volume: number | null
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
    const isLive = point.source !== 'steamdt_kline'
    const previousIsLive = previous?.source !== 'steamdt_kline'
    if (!previous || (isLive && !previousIsLive) ||
      (isLive === previousIsLive && point.localDate > previous.timestamp)) {
      const parsedVolume = point.volume == null ? null : Number(point.volume)
      dayMap[key] = {
        price,
        volume: Number.isFinite(parsedVolume) && Number(parsedVolume) >= 0 ? parsedVolume : null,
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
    volumes: dates.map((date) => dayMap[date]?.volume ?? null),
  }
}

function syncText(sync?: HistorySync | null) {
  if (!sync) return ''
  if (sync.status === 'queued') return '历史同步已排队，正在等待处理。'
  if (sync.status === 'running') {
    return sync.expected_points == null
      ? '正在获取历史行情…'
      : `历史同步中：已写入 ${sync.inserted_points || 0} / ${sync.expected_points} 条。`
  }
  if (sync.status === 'completed') {
    return `历史同步完成：数据源返回 ${sync.expected_points || 0} 条，当前可用 ${sync.available_days || 0} 个交易日。`
  }
  return '历史同步失败。'
}

export function TrendChart({ points, sync, onRetrySync, defaultRange, showVolume }: Props) {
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
    const chartColor = styles.getPropertyValue('--chart-1').trim()
    const volumeColor = styles.getPropertyValue('--chart-4').trim()
    const mutedColor = styles.getPropertyValue('--muted-foreground').trim()
    const borderColor = styles.getPropertyValue('--border').trim()
    const cardColor = styles.getPropertyValue('--surface-elevated').trim()
    const foregroundColor = styles.getPropertyValue('--foreground').trim()

    const gradient = context.createLinearGradient(0, 0, 0, 340)
    gradient.addColorStop(0, `color-mix(in oklch, ${chartColor} 20%, transparent)`)
    gradient.addColorStop(0.6, `color-mix(in oklch, ${chartColor} 5%, transparent)`)
    gradient.addColorStop(1, 'transparent')

    const segments: number[][] = []
    let current: number[] = []
    let previous: number | null = null
    trend.dates.forEach((date, index) => {
      if (!trend.dayMap[date]) return
      if (previous != null && index - previous > MAX_CONNECTED_GAP_DAYS) {
        segments.push(current)
        current = []
      }
      current.push(index)
      previous = index
    })
    if (current.length) segments.push(current)

    const datasets: ChartDataset<'line' | 'bar', (number | null)[]>[] =
      segments.map((indices, index) => ({
        type: 'line',
        label: '价格 (RMB)',
        data: trend.dates.map((date, dateIndex) =>
          indices.includes(dateIndex) ? trend.dayMap[date].price : null),
        borderColor: chartColor,
        backgroundColor: gradient,
        fill: index === 0,
        tension: 0.35,
        pointRadius: indices.length === 1 ? 3 : 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: chartColor,
        pointHoverBorderColor: cardColor,
        borderWidth: 1.5,
        spanGaps: true,
      }))

    const hasVolume = showVolume && trend.volumes.some((volume) => volume != null)
    if (hasVolume) {
      datasets.push({
        type: 'bar',
        label: '成交量',
        data: trend.volumes,
        yAxisID: 'volume',
        backgroundColor: `color-mix(in oklch, ${volumeColor} 32%, transparent)`,
        borderWidth: 0,
      })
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
          legend: { display: false },
          tooltip: {
            backgroundColor: cardColor,
            titleColor: foregroundColor,
            bodyColor: chartColor,
            borderColor,
            borderWidth: 1,
            callbacks: {
              label: (tooltip) => `¥${Number(tooltip.parsed.y || 0).toFixed(2)}`,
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
          volume: {
            display: hasVolume,
            position: 'right',
            ticks: { color: volumeColor },
            grid: { drawOnChartArea: false },
          },
        },
      },
    })
    return () => {
      chartRef.current?.destroy()
      chartRef.current = null
    }
  }, [trend, showVolume])

  if (!trend) return null
  const hasVolume = showVolume && trend.volumes.some((volume) => volume != null)

  return (
    <section aria-labelledby="trend-chart-title" className="min-w-0 border border-border bg-surface">
      <div className="flex flex-col gap-3 border-b border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <TrendingUp className="size-4 text-primary" />
            <h2 id="trend-chart-title" className="text-sm font-semibold">价格趋势</h2>
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">
            {range} 日窗口 · 当前 {trend.selectedCount} 个交易日 ·
            {hasVolume ? ' 成交量使用右轴' : ' 当前数据源未提供成交量'}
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
            <AlertTitle>历史数据同步</AlertTitle>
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
