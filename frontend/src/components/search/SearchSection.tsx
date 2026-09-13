import { AlertCircle, ScanSearch } from 'lucide-react'
import type { Suggestion } from '@/api/types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
    <section id="search" aria-labelledby="search-title" className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center py-8 sm:py-12">
      <div className="mb-6">
        <div className="mb-4 flex size-9 items-center justify-center rounded-md border border-border bg-surface text-primary">
          <ScanSearch className="size-4" />
        </div>
        <h1 id="search-title" className="text-2xl font-semibold tracking-[-0.025em] sm:text-3xl">
          饰品搜索
        </h1>
        <p className="mt-2 max-w-xl text-sm leading-6 text-muted-foreground">
          搜索并比较 CS2 饰品的多平台行情、价格趋势与 AI 分析。
        </p>
      </div>
      <div className="border-y border-border bg-surface/60 py-4 sm:px-4">
        <div className="space-y-3">
          <SearchBar {...props} disabled={props.loading} />
          {props.loading && (
            <div className="grid gap-px overflow-hidden rounded-md border border-border bg-border sm:grid-cols-3" aria-label="正在获取行情">
              <Skeleton className="h-14 rounded-none bg-surface-elevated" />
              <Skeleton className="h-14 rounded-none bg-surface-elevated" />
              <Skeleton className="h-14 rounded-none bg-surface-elevated" />
            </div>
          )}
          {props.error && !props.loading && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>分析请求失败</AlertTitle>
              <AlertDescription>{props.error}</AlertDescription>
            </Alert>
          )}
        </div>
      </div>
      <div className="mt-5 grid gap-px overflow-hidden rounded-md border border-border bg-border text-xs sm:grid-cols-3">
        {[
          ['多平台行情', '统一比较在售价与求购深度'],
          ['价格趋势', '基于现有历史数据展示波动'],
          ['AI 辅助', '按需生成市场解读与风险提示'],
        ].map(([title, detail]) => (
          <div key={title} className="bg-surface px-4 py-3">
            <div className="font-medium text-foreground">{title}</div>
            <div className="mt-1 text-muted-foreground">{detail}</div>
          </div>
        ))}
      </div>
    </section>
  )
}
