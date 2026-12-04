import { AlertCircle, BarChart3, ListChecks, ScanSearch, Sparkles, TrendingUp } from 'lucide-react'
import type { HistoryItem, Suggestion, User } from '@/api/types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Skeleton } from '@/components/ui/skeleton'
import { SearchBar } from '@/components/SearchBar'

interface Props {
  value: string
  loading: boolean
  loadingStatus: string
  error: string
  onChange: (value: string) => void
  onSubmit: () => void
  onSelect: (item: Suggestion) => void
  onRecentSelect: (item: HistoryItem) => void
  user: User | null
  onExampleSelect: (value: string) => void
}

const examplePool = [
  'AWP | 二西莫夫',
  'AWP | 毛细血管',
  'AK-47 | 红线',
  'M4A1-S | 印花集',
  'M4A4 | 皇帝',
  '沙漠之鹰 | 印花集',
]

function pickExamples(count: number) {
  const pool = [...examplePool]
  for (let index = pool.length - 1; index > 0; index -= 1) {
    const randomIndex = Math.floor(Math.random() * (index + 1))
    ;[pool[index], pool[randomIndex]] = [pool[randomIndex], pool[index]]
  }
  return pool.slice(0, count)
}

const examples = pickExamples(3)

export function SearchSection(props: Props) {
  const capabilities = [
    { title: '多平台行情', detail: '统一比较在售价与求购深度，把握市场真实情况。', icon: BarChart3 },
    { title: '价格趋势', detail: '基于现有历史数据展示波动，识别价格区间。', icon: TrendingUp },
    { title: 'AI 辅助', detail: '按需生成市场解读与风险提示，提供更多参考视角。', icon: Sparkles },
  ]

  return (
    <section id="search" aria-labelledby="search-title" className="relative mx-auto w-full max-w-[1600px] flex-1 overflow-hidden pt-5 pb-8 sm:pt-10 sm:pb-14 lg:pt-12 lg:pb-16">
      <div className="pointer-events-none absolute inset-0 z-0 overflow-hidden" aria-hidden="true">
        <div className="absolute -top-24 right-[-8%] h-80 w-3/5 rounded-full bg-primary/6 blur-3xl" />
        <div className="absolute right-0 bottom-0 h-[52%] w-full opacity-20 [mask-image:linear-gradient(to_left,black_30%,transparent_100%)] sm:opacity-40" style={{
          backgroundImage: 'linear-gradient(to right, color-mix(in oklch, var(--border) 72%, transparent) 1px, transparent 1px), linear-gradient(to bottom, color-mix(in oklch, var(--border) 72%, transparent) 1px, transparent 1px)',
          backgroundSize: '64px 44px',
        }} />
        <svg className="absolute right-0 bottom-0 h-[50%] w-[92%] text-primary opacity-25 [mask-image:linear-gradient(to_left,black_55%,transparent_100%)] sm:opacity-45" viewBox="0 0 800 280" preserveAspectRatio="none">
          <defs>
            <linearGradient id="search-trend-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="currentColor" stopOpacity="0.18" />
              <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path d="M0 252 L72 230 L138 238 L208 194 L276 208 L344 151 L414 174 L486 112 L558 130 L632 74 L704 88 L800 30 L800 280 L0 280 Z" fill="url(#search-trend-fill)" />
          <polyline points="0,252 72,230 138,238 208,194 276,208 344,151 414,174 486,112 558,130 632,74 704,88 800,30" fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </svg>
        <div className="absolute inset-x-0 bottom-0 h-32 bg-gradient-to-t from-background to-transparent" />
      </div>

      <div className="relative z-10">
        <div className="mb-6 max-w-4xl sm:mb-8">
          <div className="mb-4 flex items-center gap-2 text-[11px] font-semibold tracking-[0.2em] text-primary">
            <ScanSearch className="size-4" />CS2 MARKET SEARCH
          </div>
          <h1 id="search-title" className="text-3xl font-semibold tracking-[-0.04em] sm:text-4xl lg:text-[42px]">
            饰品搜索
          </h1>
          <p className="mt-3 max-w-3xl text-sm leading-6 text-muted-foreground sm:text-base">
            搜索并比较 CS2 饰品的多平台行情、价格趋势与 AI 分析。
          </p>
        </div>

        <div className="border-y border-border py-4">
          <div className="space-y-3">
            <div className="[&_input]:h-12 [&_button]:h-12 sm:[&_input]:h-14 sm:[&_button]:h-14 sm:[&_button]:px-6">
              <SearchBar {...props} disabled={props.loading} />
            </div>
            {props.loading && (
              <div aria-live="polite" aria-label={props.loadingStatus || '正在获取行情'}>
                <p className="mb-2 text-xs text-muted-foreground">{props.loadingStatus || '正在获取行情…'}</p>
                <div className="grid gap-px overflow-hidden rounded-md border border-border bg-border sm:grid-cols-3">
                  <Skeleton className="h-14 rounded-none bg-surface-elevated" />
                  <Skeleton className="h-14 rounded-none bg-surface-elevated" />
                  <Skeleton className="h-14 rounded-none bg-surface-elevated" />
                </div>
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
          <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span className="mr-1">试试：</span>
            {examples.map((example) => (
              <button key={example} type="button" disabled={props.loading} onClick={() => props.onExampleSelect(example)} className="rounded-full border border-border bg-surface/70 px-3 py-1.5 text-foreground/80 hover:border-primary/50 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50">
                {example}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-7 grid gap-8 border-t border-border pt-7 sm:mt-10 sm:pt-9 lg:grid-cols-[minmax(0,2.2fr)_minmax(280px,0.8fr)] lg:gap-10 xl:gap-14">
          <div>
            <h2 className="text-lg font-semibold tracking-tight">你可以查看</h2>
            <div className="mt-5 grid divide-y divide-border sm:grid-cols-3 sm:divide-x sm:divide-y-0">
              {capabilities.map(({ title, detail, icon: Icon }) => (
                <div key={title} className="py-5 first:pt-0 sm:px-5 sm:py-0 sm:first:pl-0">
                  <div className="mb-4 flex size-9 items-center justify-center rounded-md border border-primary/20 bg-primary/10 text-primary">
                    <Icon className="size-4" />
                  </div>
                  <h3 className="text-sm font-semibold">{title}</h3>
                  <p className="mt-2 max-w-xs text-xs leading-5 text-muted-foreground">{detail}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="border-t border-border pt-7 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-9">
            <div className="flex items-center gap-2">
              <ListChecks className="size-4 text-primary" />
              <h2 className="text-lg font-semibold tracking-tight">如何使用</h2>
            </div>
            <ol className="mt-5 space-y-5">
              {[
                ['输入饰品名', '输入想查询的 CS2 饰品。'],
                ['选择磨损', '从联想结果中选择磨损区间。'],
                ['查看行情', '比较价格、趋势与市场深度。'],
              ].map(([title, detail], index) => (
                <li key={title} className="flex gap-3">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-full border border-primary/35 bg-primary/10 text-xs font-semibold text-primary">{index + 1}</span>
                  <div><div className="text-sm font-medium">{title}</div><div className="mt-1 text-xs leading-5 text-muted-foreground">{detail}</div></div>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </section>
  )
}
