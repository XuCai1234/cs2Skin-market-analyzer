import { ArrowDown, Layers3 } from 'lucide-react'
import type { PlatformPrice } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatMoney } from '@/utils/format'

export function PlatformComparison({ prices }: { prices: PlatformPrice[] }) {
  if (!prices.length) return null
  const validPrices = prices.map((item) => item.sell_price).filter((price) => price > 0)
  const lowest = validPrices.length ? Math.min(...validPrices) : 0

  return (
    <Card className="shadow-sm">
      <CardHeader>
        <div className="flex items-center gap-2">
          <Layers3 className="size-4 text-primary" />
          <CardTitle>多平台比价</CardTitle>
        </div>
        <CardDescription>比较现有平台的在售价、求购价和市场深度</CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>平台</TableHead>
              <TableHead className="text-right">在售价</TableHead>
              <TableHead className="text-right">较最低价</TableHead>
              <TableHead className="text-right">在售数</TableHead>
              <TableHead className="text-right">求购价</TableHead>
              <TableHead className="text-right">求购数</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {prices.map((price, index) => {
              const difference = lowest > 0 && price.sell_price > 0 ? price.sell_price - lowest : null
              const isLowest = difference === 0
              return (
                <TableRow key={`${price.platform}-${index}`}>
                  <TableCell className="font-medium">
                    <div className="flex items-center gap-2">
                      {price.platform}
                      {isLowest && <Badge><ArrowDown />最低</Badge>}
                    </div>
                  </TableCell>
                  <TableCell className="text-right font-medium tabular-nums">¥{formatMoney(price.sell_price)}</TableCell>
                  <TableCell className="text-right tabular-nums text-muted-foreground">
                    {difference == null ? '—' : difference === 0 ? '基准' : `+¥${formatMoney(difference)}`}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{price.sell_count}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {price.bidding_price > 0 ? `¥${formatMoney(price.bidding_price)}` : '—'}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {price.bidding_count > 0 ? price.bidding_count : '—'}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
