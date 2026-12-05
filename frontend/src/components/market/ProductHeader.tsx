import { Bookmark, Check } from 'lucide-react'
import type { Analysis, User, WearOption } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ItemImage } from '@/components/ItemImage'
import { AUTH_ENABLED } from '@/lib/env'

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
  const fallbackWear = analysis.wear_fallback
    ? wears.find((wear) => wear.hash_name === analysis.wear_fallback?.to)?.name || '其他磨损'
    : ''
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
              {analysis.wear_fallback && (
                <Badge
                  variant="outline"
                  className="border-warning/40 font-normal text-warning"
                  title={`${analysis.wear_fallback.from} 在 SteamDT 暂无报价，已自动改用 ${analysis.wear_fallback.to}`}
                >
                  已回退到{fallbackWear}
                </Badge>
              )}
              <Button
                size="sm"
                variant={favorited ? 'secondary' : 'outline'}
                disabled={favoriteBusy}
                title={!user && AUTH_ENABLED ? '登录后收藏' : favorited ? '取消收藏' : '收藏饰品'}
                onClick={onToggleFavorite}
              >
                <Bookmark className={favorited ? 'fill-current' : undefined} />{favorited ? '已收藏' : '收藏'}
              </Button>
            </div>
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
