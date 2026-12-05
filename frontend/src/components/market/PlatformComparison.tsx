import { ArrowDown, Layers3 } from 'lucide-react'
import type { PlatformPrice } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatMoney } from '@/utils/format'

const FLAG_TEXT: Record<string, string> = {
  stale_quote: '报价更新时间超过 15 分钟',
  missing_timestamp: '数据源没有提供更新时间',
  future_timestamp: '更新时间晚于当前时间',
  inverted_own_book: '同平台求购价高于在售价（盘口倒挂）',
  crossed_market: '求购价高于全市场最低在售价',
}

function rowWarnings(price: PlatformPrice) {
  const flags = price.validation_flags || []
  const warnings: { key: string; label: string }[] = []
  if (price.is_stale) warnings.push({ key: 'stale', label: '过期报价' })
  if (flags.includes('inverted_own_book') || flags.includes('crossed_market')) {
    warnings.push({ key: 'inverted', label: '求购价倒挂' })
  }
  if (flags.includes('missing_timestamp')) warnings.push({ key: 'no-time', label: '无更新时间' })
  return warnings
}

export function PlatformComparison({ prices }: { prices: PlatformPrice[] }) {
  if (!prices.length) return null
  const validPrices = prices.map((item) => item.sell_price).filter((price) => price > 0)
  const lowest = validPrices.length ? Math.min(...validPrices) : 0
  const rows = prices.map((price, index) => {
    const difference = lowest > 0 && price.sell_price > 0 ? price.sell_price - lowest : null
    return {
      price,
      index,
      difference,
      isLowest: difference === 0,
      warnings: rowWarnings(price),
      warningTitle: (price.validation_flags || []).map((flag) => FLAG_TEXT[flag] || flag).join('；') || undefined,
    }
  })
  const differenceText = (difference: number | null) => (difference == null ? '—' : difference === 0 ? '基准' : `+¥${formatMoney(difference)}`)
  return (
    <section aria-labelledby="platform-comparison-title" className="border border-border bg-surface">
      <div className="border-b border-border px-4 py-3"><div className="flex items-center gap-2"><Layers3 className="size-4 text-primary" /><h2 id="platform-comparison-title" className="text-sm font-semibold">多平台比价</h2></div><p className="mt-1 text-[11px] text-muted-foreground">在售价、求购价与市场深度；标记为「过期」的平台报价不计入顶部在售总量</p></div>

      {/* 手机端：对比行；桌面端：数据表 */}
      <ul className="lg:hidden">
        {rows.map(({ price, index, difference, isLowest, warnings, warningTitle }) => (
          <li key={`${price.platform}-${index}`} className="border-b border-border px-4 py-3 last:border-b-0">
            <div className="flex items-start justify-between gap-3">
              <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                <span className="text-sm font-medium">{price.platform}</span>
                {isLowest && <Badge variant="secondary"><ArrowDown />最低</Badge>}
                {warnings.map((warning) => <Badge key={warning.key} variant="outline" title={warningTitle}>{warning.label}</Badge>)}
              </div>
              <div className="shrink-0 text-right">
                <div className="text-sm font-semibold tabular-nums">¥{formatMoney(price.sell_price)}</div>
                <div className="text-[11px] tabular-nums text-muted-foreground">{differenceText(difference)}</div>
              </div>
            </div>
            <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] tabular-nums text-muted-foreground">
              <span>在售 <span className="font-medium text-foreground">{price.sell_count}</span></span>
              <span>求购 {price.bidding_price > 0 ? `¥${formatMoney(price.bidding_price)}` : '—'} × {price.bidding_count > 0 ? price.bidding_count : '—'}</span>
            </div>
          </li>
        ))}
      </ul>

      <div className="hidden overflow-x-auto lg:block"><Table className="min-w-[680px]">
        <TableHeader><TableRow className="hover:bg-transparent"><TableHead>平台</TableHead><TableHead className="text-right">在售价</TableHead><TableHead className="text-right">较最低价</TableHead><TableHead className="text-right">在售数</TableHead><TableHead className="text-right">求购价</TableHead><TableHead className="text-right">求购数</TableHead></TableRow></TableHeader>
        <TableBody>{rows.map(({ price, index, difference, isLowest, warnings, warningTitle }) => (
          <TableRow key={`${price.platform}-${index}`}><TableCell className="font-medium"><div className="flex flex-wrap items-center gap-2">{price.platform}{isLowest && <Badge variant="secondary"><ArrowDown />最低</Badge>}{warnings.map((warning) => <Badge key={warning.key} variant="outline" title={warningTitle}>{warning.label}</Badge>)}</div></TableCell><TableCell className="text-right font-medium tabular-nums">¥{formatMoney(price.sell_price)}</TableCell><TableCell className="text-right tabular-nums text-muted-foreground">{differenceText(difference)}</TableCell><TableCell className="text-right tabular-nums">{price.sell_count}</TableCell><TableCell className="text-right tabular-nums">{price.bidding_price > 0 ? `¥${formatMoney(price.bidding_price)}` : '—'}</TableCell><TableCell className="text-right tabular-nums">{price.bidding_count > 0 ? price.bidding_count : '—'}</TableCell></TableRow>
        ))}</TableBody>
      </Table></div>
    </section>
  )
}
