import type { TrendPoint } from '../api/types'

export function dailyTrend(points: TrendPoint[]): TrendPoint[] {
  const byDay = new Map<string, TrendPoint>()
  for (const point of points) {
    const day = String(point.localDate || '').slice(0, 10)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) continue
    const previous = byDay.get(day)
    const synced = String(point.source || '').startsWith('steamdt_web_trend:')
    const previousSynced = String(previous?.source || '').startsWith('steamdt_web_trend:')
    if (!previous || (synced && !previousSynced) || (synced === previousSynced && point.localDate > previous.localDate)) {
      byDay.set(day, point)
    }
  }
  return [...byDay.entries()].sort(([left], [right]) => left.localeCompare(right)).map(([, point]) => point)
}
