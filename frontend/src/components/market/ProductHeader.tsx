import { Bookmark, Box, Check, Star } from 'lucide-react'
import type { Analysis, User, WearOption } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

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

export function ProductHeader({
  analysis,
  user,
  wears,
  selectedHash,
  favorited,
  favoriteBusy,
  onWearSelect,
  onToggleFavorite,
}: Props) {
  return (
    <Card className="bg-card/90 shadow-sm">
      <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
            <Box className="size-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate text-lg font-semibold sm:text-xl">{analysis.name}</h1>
              <Badge variant="outline">实时行情</Badge>
            </div>
            <p className="mt-1 truncate text-xs text-muted-foreground">
              {analysis.market_hash_name || 'CS2 市场商品'}
            </p>
          </div>
        </div>

        {wears.length > 1 && (
          <Tabs
            className="min-w-0 max-w-full"
            value={selectedHash}
            onValueChange={(value) => {
              const wear = wears.find((item) => item.hash_name === value)
              if (wear) onWearSelect(wear)
            }}
          >
            <TabsList className="max-w-full justify-start overflow-x-auto">
              {wears.map((wear) => (
                <TabsTrigger key={wear.hash_name} value={wear.hash_name}>
                  {wear.hash_name === selectedHash && <Check />}
                  {wear.name}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        )}

        {user && analysis.template_id > 0 && (
          <Button
            variant={favorited ? 'secondary' : 'outline'}
            disabled={favoriteBusy}
            onClick={onToggleFavorite}
          >
            {favorited ? <Star className="fill-current" /> : <Bookmark />}
            {favorited ? '已收藏' : '收藏'}
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
