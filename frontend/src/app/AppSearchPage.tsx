import { useCallback, useEffect, useRef, useState } from 'react'
import { BarChart3, Menu, RefreshCw, Sparkles } from 'lucide-react'
import { SearchBar } from '@/components/SearchBar'
import { ItemImage } from '@/components/ItemImage'
import { api } from '@/api/client'
import type { HistoryItem, RandomItem, Suggestion, User } from '@/api/types'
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
  onPickItem: (name: string, marketHashName: string) => void
}

const ROWS_PER_BATCH = 3
const MAX_ROWS = 100

/** Android 应用专用搜索页：56px 顶栏 + 搜索流 + 随机饰品（每次刷新追加 3 行，最多 100 行） */
export function AppSearchPage({ value, loading, user, examples, onChange, onSubmit, onSelect, onRecentSelect, onExampleSelect, onPickItem }: Props) {
  const openMenu = useOpenMenu()
  const [items, setItems] = useState<RandomItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const idsRef = useRef<string[]>([])
  const busyRef = useRef(false)
  const startedRef = useRef(false)
  const rows = Math.floor(items.length / 2)

  const loadBatch = useCallback(async () => {
    if (busyRef.current) return
    if (idsRef.current.length >= MAX_ROWS * 2) return
    busyRef.current = true
    setBusy(true)
    setError('')
    try {
      const next = await api.randomItems(ROWS_PER_BATCH * 2, idsRef.current)
      idsRef.current = [...idsRef.current, ...next.map((item) => item.id)]
      setItems((prev) => [...prev, ...next])
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '随机饰品加载失败')
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (startedRef.current) return
    startedRef.current = true
    void loadBatch()
  }, [loadBatch])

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

        <section aria-label="随机饰品" className="flex flex-col gap-3 pb-4">
          <div className="flex items-center justify-between">
            <div className="flex items-baseline gap-2">
              <h2 className="text-sm font-semibold">随机饰品</h2>
              <span className="text-[10px] tabular-nums text-muted-foreground">{rows}/{MAX_ROWS} 行</span>
            </div>
            <button
              type="button"
              onClick={() => void loadBatch()}
              disabled={busy || rows >= MAX_ROWS}
              aria-label="再生成 3 行"
              className="inline-flex size-8 items-center justify-center rounded border border-border bg-surface-elevated text-muted-foreground disabled:opacity-40"
            >
              <RefreshCw className={`size-4 ${busy ? 'animate-spin' : ''}`} />
            </button>
          </div>

          {error && <p className="text-xs text-destructive">{error}</p>}

          <div className="grid grid-cols-2 gap-2">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onPickItem(item.name, item.market_hash_name)}
                className="flex min-w-0 flex-col gap-1.5 rounded-md border border-border bg-surface p-2 text-left transition-colors active:border-primary"
              >
                <ItemImage src={item.image_url} alt={item.name} frameClassName="aspect-[4/3] w-full rounded" />
                <span className="line-clamp-2 text-[12px] leading-4">{item.name}</span>
              </button>
            ))}
            {busy && items.length === 0 && Array.from({ length: 6 }).map((_, index) => (
              <div key={index} className="aspect-[4/3] animate-pulse rounded-md border border-border bg-surface-elevated" />
            ))}
          </div>
        </section>
      </main>
    </div>
  )
}
