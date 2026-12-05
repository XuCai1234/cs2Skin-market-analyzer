import { BarChart3, Menu, Sparkles, TrendingUp } from 'lucide-react'
import { SearchBar } from '@/components/SearchBar'
import type { HistoryItem, Suggestion, User } from '@/api/types'
import { useOpenMenu } from '@/components/layout/menu-context'

interface Props {
  value: string
  loading: boolean
  user: User | null
  examples: string[]
  onChange: (value: string) => void
  onSubmit: () => void
  onSelect: (item: Suggestion) => void
  onRecentSelect: (item: HistoryItem) => void
  onExampleSelect: (keyword: string) => void
}

const capabilities = [
  { title: '多平台行情', detail: '统一比较在售价与求购深度，把握市场真实情况。', icon: BarChart3 },
  { title: '价格趋势', detail: '基于历史数据展示波动，识别价格区间。', icon: TrendingUp },
  { title: 'AI 辅助', detail: '按需生成市场解读与风险提示，提供更多参考视角。', icon: Sparkles },
]

/** Android 应用专用搜索页：56px 顶栏 + 单列搜索流 */
export function AppSearchPage({ value, loading, user, examples, onChange, onSubmit, onSelect, onRecentSelect, onExampleSelect }: Props) {
  const openMenu = useOpenMenu()
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-surface px-4">
        <button type="button" onClick={openMenu} aria-label="打开菜单" className="inline-flex size-9 shrink-0 items-center justify-center rounded border border-border bg-surface-elevated">
          <Menu className="size-5" />
        </button>
        <div className="flex min-w-0 items-center gap-2">
          <span className="inline-flex size-7 shrink-0 items-center justify-center rounded bg-primary text-primary-foreground">
            <BarChart3 className="size-4" />
          </span>
          <span className="truncate text-sm font-semibold">CS2饰品哨兵</span>
        </div>
      </header>

      <main className="flex flex-1 flex-col gap-6 px-4 pt-6">
        <section className="flex flex-col gap-1.5">
          <div className="flex items-center gap-1.5 text-primary">
            <Sparkles className="size-3.5" />
            <span className="text-[11px] font-medium tracking-wider">CS2 MARKET SEARCH</span>
          </div>
          <h1 className="text-[20px] leading-7 font-semibold tracking-[-0.3px]">饰品搜索</h1>
          <p className="text-sm leading-6 text-muted-foreground">搜索并比较 CS2 饰品的多平台行情、价格趋势与 AI 分析。</p>
        </section>

        <section className="flex flex-col gap-3 border-y border-border py-4">
          <SearchBar
            value={value}
            disabled={loading}
            user={user}
            onChange={onChange}
            onSubmit={onSubmit}
            onSelect={onSelect}
            onRecentSelect={onRecentSelect}
          />
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] text-muted-foreground">试试：</span>
            {examples.map((keyword) => (
              <button
                key={keyword}
                type="button"
                onClick={() => onExampleSelect(keyword)}
                className="rounded-full border border-border bg-surface px-3 py-1 text-[11px] text-foreground"
              >
                {keyword}
              </button>
            ))}
          </div>
        </section>

        <section aria-label="你可以查看" className="flex flex-col gap-4 pb-4">
          <h2 className="text-sm font-semibold">你可以查看</h2>
          {capabilities.map(({ title, detail, icon: Icon }) => (
            <div key={title} className="flex items-start gap-3">
              <span className="inline-flex size-9 shrink-0 items-center justify-center rounded border border-border bg-surface-elevated text-primary">
                <Icon className="size-4" />
              </span>
              <div className="min-w-0">
                <div className="text-sm font-medium">{title}</div>
                <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{detail}</p>
              </div>
            </div>
          ))}
        </section>
      </main>
    </div>
  )
}
