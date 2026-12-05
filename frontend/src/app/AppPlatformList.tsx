import { Bookmark, TrendingDown } from 'lucide-react'
import type { PlatformPrice } from '@/api/types'
import { formatMoney } from '@/utils/format'

/** Android 应用专用：平台比价卡片列表（替代 Web 的宽表格） */
export function AppPlatformList({ prices }: { prices: PlatformPrice[] }) {
  if (!prices.length) return null
  const valid = prices.map((item) => item.sell_price).filter((price) => price > 0)
  const lowest = valid.length ? Math.min(...valid) : 0
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between px-1">
        <span className="text-sm font-semibold">多平台比价</span>
        <span className="text-[11px] text-muted-foreground">{prices.length} 个平台报价</span>
      </div>
      {prices.map((price, index) => {
        const diff = lowest > 0 && price.sell_price > 0 ? price.sell_price - lowest : null
        const isLowest = diff === 0
        return (
          <div key={`${price.platform}-${index}`} className={`rounded-md border p-3 ${isLowest ? 'border-primary/60 bg-surface-elevated' : 'border-border bg-surface'}`}>
            <div className="flex items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-1.5">
                <span className="truncate text-sm font-semibold">{price.platform}</span>
                {isLowest && (
                  <span className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-primary/15 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                    <TrendingDown className="size-3" />最低
                  </span>
                )}
                {price.is_stale && (
                  <span className="shrink-0 rounded-full border border-warning/40 px-1.5 py-0.5 text-[10px] text-warning">过期报价</span>
                )}
              </div>
              <div className="shrink-0 text-right">
                <span className="font-semibold tabular-nums">¥{formatMoney(price.sell_price)}</span>
                <span className="ml-1.5 text-[11px] tabular-nums text-muted-foreground">
                  {diff == null ? '—' : diff === 0 ? '基准' : `+${formatMoney(diff)}`}
                </span>
              </div>
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] tabular-nums text-muted-foreground">
              <span>在售 <span className="text-foreground">{price.sell_count}</span></span>
              <span>求购 {price.bidding_price > 0 ? `¥${formatMoney(price.bidding_price)}` : '—'}</span>
              <span>求购数 <span className="text-foreground">{price.bidding_count > 0 ? price.bidding_count : '—'}</span></span>
            </div>
          </div>
        )
      })}
      <p className="flex items-center gap-1 px-1 pt-1 text-[10px] text-muted-foreground">
        <Bookmark className="size-3" />标记「过期报价」的平台不计入顶部在售总量
      </p>
    </div>
  )
}
