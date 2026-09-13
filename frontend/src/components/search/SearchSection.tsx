import { AlertCircle, ScanSearch } from 'lucide-react'
import type { Suggestion } from '@/api/types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { SearchBar } from '@/components/SearchBar'

interface Props {
  value: string
  loading: boolean
  error: string
  onChange: (value: string) => void
  onSubmit: () => void
  onSelect: (item: Suggestion) => void
}

export function SearchSection(props: Props) {
  return (
    <section aria-labelledby="search-title">
      <Card className="border-border/80 bg-card/90 shadow-sm">
        <CardHeader className="pb-1">
          <div className="mb-2 flex size-9 items-center justify-center rounded-lg bg-primary/12 text-primary">
            <ScanSearch className="size-4.5" />
          </div>
          <CardTitle id="search-title" className="text-xl sm:text-2xl">
            搜索 CS2 饰品
          </CardTitle>
          <CardDescription>
            输入中文名或市场名称，获取多平台行情、价格趋势与 AI 分析。
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <SearchBar {...props} disabled={props.loading} />
          {props.loading && (
            <div className="grid gap-2 pt-1 sm:grid-cols-3" aria-label="正在获取行情">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          )}
          {props.error && !props.loading && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>分析请求失败</AlertTitle>
              <AlertDescription>{props.error}</AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
