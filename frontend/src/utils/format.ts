export function formatMoney(value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) return '—'
  return Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

export function formatPercent(value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) return '—'
  return `${value >= 0 ? '+' : ''}${(value * 100).toFixed(2)}%`
}

export function formatError(error: unknown) {
  return error instanceof Error ? error.message : '请求失败，请稍后重试'
}

export function supplyDemandText(ratio: number | null) {
  if (ratio == null || !Number.isFinite(ratio)) return '暂无有效求购数据'
  const status = ratio <= 1 ? '需求偏强' : ratio <= 3 ? '供需均衡' : '供给偏高'
  return `供需比 ${ratio.toFixed(2)} · ${status}`
}
