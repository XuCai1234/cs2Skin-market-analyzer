import { Bookmark, Check, Star } from 'lucide-react'
import type { Analysis, User, WearOption } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'
import { formatMoney, formatPercent } from '@/utils/format'
import { ItemImage } from '@/components/ItemImage'

interface Props {
  analysis: Analysis
  user: User | null
  wears: WearOption[]
  selectedHash: string
  favorited: boolean
  favoriteBusy: boolean
  onWearSelect: (wear: WearOption) => void
  onToggleFavorite: () => void
}

export function ProductHeader({ analysis, user, wears, selectedHash, favorited, favoriteBusy, onWearSelect, onToggleFavorite }: Props) {
  const changePositive = (analysis.change_7d || 0) >= 0
  return (
    <header className="border-b border-border bg-surface px-4 py-4 sm:px-5">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-center">
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <ItemImage
            src={analysis.image_url}
            alt={analysis.name}
            loading="eager"
            frameClassName="h-20 w-28 rounded-md border border-border sm:h-24 sm:w-36"
            className="p-1"
          />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate text-xl font-semibold tracking-[-0.025em] sm:text-2xl">{analysis.name}</h1>
              <Badge variant="outline" className="font-normal">实时行情</Badge>
              {user && analysis.template_id > 0 && (
                <Button size="sm" variant={favorited ? 'secondary' : 'outline'} disabled={favoriteBusy} onClick={onToggleFavorite}>
                  {favorited ? <Star className="fill-current" /> : <Bookmark />}{favorited ? '已收藏' : '收藏'}
                </Button>
              )}
            </div>
            <p className="mt-1 truncate text-xs text-muted-foreground">{analysis.market_hash_name || 'CS2 市场商品'}</p>
          </div>
        </div>
        <div className="flex items-center gap-5 sm:gap-8">
          <div><div className="text-[11px] text-muted-foreground">当前价格</div><div className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">¥{formatMoney(analysis.current_price)}</div></div>
          <div className="border-l border-border pl-5 sm:pl-8">
            <div className="text-[11px] text-muted-foreground">7 日涨跌</div>
            <div className={cn('mt-0.5 text-lg font-semibold tabular-nums', changePositive ? 'text-positive' : 'text-destructive')}>{formatPercent(analysis.change_7d)}</div>
          </div>
        </div>
      </div>
      {wears.length > 1 && (
        <Tabs className="mt-4 min-w-0 max-w-full" value={selectedHash} onValueChange={(value) => { const wear = wears.find((item) => item.hash_name === value); if (wear) onWearSelect(wear) }}>
          <TabsList className="max-w-full justify-start overflow-x-auto bg-transparent p-0">
            {wears.map((wear) => <TabsTrigger key={wear.hash_name} value={wear.hash_name} className="data-active:bg-surface-elevated">{wear.hash_name === selectedHash && <Check />}{wear.name}</TabsTrigger>)}
          </TabsList>
        </Tabs>
      )}
    </header>
  )
}
