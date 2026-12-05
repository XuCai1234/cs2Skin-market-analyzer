import { Bookmark, ExternalLink, TrendingDown } from 'lucide-react'
import type { PlatformPrice } from '@/api/types'
import { formatMoney } from '@/utils/format'
import { cn } from '@/lib/utils'
import { platformUrl } from './platform-links'

/** Android 应用专用：平台比价卡片列表，每行可跳官网并同步底栏 */
export function AppPlatformList({ prices, marketHashName, onSelect }: {
  prices: PlatformPrice[]
  marketHashName?: string
  onSelect?: (platform: string) => void
}) {
  if (!prices.length) return null
  const valid = prices.map((item) => item.sell_price).filter((price) => price > 0)
  const lowest = valid.length ? Math.min(...valid) : 0
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between px-1">
        <span className="text-[15px] font-semibold">多平台比价</span>
        <span className="text-[11px] text-muted-foreground">{prices.length} 个平台报价</span>
      </div>
      {prices.map((price, index) => {
        const diff = lowest > 0 && price.sell_price > 0 ? price.sell_price - lowest : null
        const isLowest = diff === 0
        return (
          <a
            key={price.platform + index}
            href={platformUrl(price.platform, marketHashName || '')}
            target="_blank"
            rel="noreferrer noopener"
            aria-label={'打开 ' + price.platform + ' 官网'}
            onClick={() => onSelect?.(price.platform)}
            className={cn(
              'flex h-14 items-center justify-between rounded-xl border px-3.5 transition-all duration-200 active:scale-[0.99]',
              isLowest ? 'border-primary bg-surface-elevated' : 'border-border bg-surface',
            )}
          >
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate text-[13px] font-semibold">{price.platform}</span>
              {isLowest && (
                <span className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-primary/15 px-1.5 py-0.5 text-[9px] font-medium text-primary">
                  <TrendingDown className="size-2.5" />最低
                </span>
              )}

            </div>
            <div className="flex shrink-0 items-center gap-2">
              <div className="text-right">
                <span className="text-[14px] font-semibold tabular-nums">¥{formatMoney(price.sell_price)}</span>
                <span className="ml-2 text-[10px] tabular-nums text-muted-foreground">{diff == null ? '—' : diff === 0 ? '基准' : '+' + formatMoney(diff)}</span>
              </div>
              <ExternalLink className="size-3.5 text-muted-foreground" />
            </div>
          </a>
        )
      })}
      <p className="flex items-center gap-1 px-1 pt-1 text-[10px] text-muted-foreground">
        <Bookmark className="size-3" />点击任意平台可跳转官网
      </p>
    </div>
  )
}
