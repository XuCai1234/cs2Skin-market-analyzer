export function money(value: number | null | undefined): string {
  return value == null ? '—' : `¥${value.toFixed(2)}`
}

export function percent(value: number | null | undefined): string {
  if (value == null) return '—'
  return `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}%`
}

export function plainPercent(value: number | null | undefined): string {
  return value == null ? '—' : `${value.toFixed(0)}%`
}
