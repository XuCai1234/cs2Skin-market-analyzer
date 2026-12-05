import { Bookmark, Clock3, History } from 'lucide-react'
import type { Favorite, HistoryItem } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { formatMoney } from '@/utils/format'
import { ItemImage } from '@/components/ItemImage'

interface Props {
  kind: 'history' | 'favorites'
  history: HistoryItem[]
  favorites: Favorite[]
  loading: boolean
  onClose: () => void
  onHistorySelect: (item: HistoryItem) => void
  onFavoriteSelect: (item: Favorite) => void
}

export function ActivitySheet({ kind, history, favorites, loading, onClose, onHistorySelect, onFavoriteSelect }: Props) {
  const isHistory = kind === 'history'
  const empty = isHistory ? history.length === 0 : favorites.length === 0

  return (
    <Sheet open onOpenChange={(open) => { if (!open) onClose() }}>
      <SheetContent className="pt-[env(safe-area-inset-top)] sm:max-w-md">
        <SheetHeader className="border-b">
          <SheetTitle className="flex items-center gap-2">
            {isHistory ? <History className="size-4" /> : <Bookmark className="size-4" />}
            {isHistory ? '历史记录' : '我的收藏'}
          </SheetTitle>
          <SheetDescription>
            {isHistory ? '最近搜索过的 CS2 饰品' : '已收藏的市场商品'}
          </SheetDescription>
        </SheetHeader>
        <ScrollArea className="min-h-0 flex-1 px-3">
          <div className="space-y-1 py-2">
            {loading && Array.from({ length: 5 }).map((_, index) => (
              <Skeleton className="h-16 w-full" key={index} />
            ))}
            {!loading && empty && (
              <div className="flex min-h-48 flex-col items-center justify-center text-center text-sm text-muted-foreground">
                {isHistory ? <Clock3 className="mb-3 size-6" /> : <Bookmark className="mb-3 size-6" />}
                {isHistory ? '暂无搜索记录' : '暂无收藏商品'}
              </div>
            )}
            {!loading && isHistory && history.map((item, index) => (
              <Button
                variant="ghost"
                className="h-auto w-full justify-start px-3 py-3 text-left"
                key={`${item.created_at}-${item.keyword}-${index}`}
                onClick={() => onHistorySelect(item)}
              >
                <ItemImage src={item.image_url} alt="" frameClassName="mr-3 h-10 w-14 rounded-md border border-border/70" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{item.display_name || item.keyword}</span>
                  <span className="mt-1 block truncate text-xs font-normal text-muted-foreground">
                    {item.created_at || ''}
                  </span>
                </span>
              </Button>
            ))}
            {!loading && !isHistory && favorites.map((item) => (
              <Button
                variant="ghost"
                className="h-auto w-full justify-start px-3 py-3 text-left"
                key={`${item.template_id}-${item.market_hash_name || item.name}`}
                onClick={() => onFavoriteSelect(item)}
              >
                <ItemImage src={item.image_url} alt="" frameClassName="mr-3 h-10 w-14 rounded-md border border-border/70" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{item.name}</span>
                  <span className="mt-1 block truncate text-xs font-normal text-muted-foreground">
                    收藏于 {item.added_at || '—'}
                  </span>
                </span>
                <Badge variant="secondary" className="shrink-0 tabular-nums">¥{formatMoney(item.current_price)}</Badge>
              </Button>
            ))}
          </div>
        </ScrollArea>
      </SheetContent>
    </Sheet>
  )
}
