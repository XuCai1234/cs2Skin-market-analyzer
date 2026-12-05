import { useCallback, useEffect, useRef, useState } from 'react'
import { BarChart3, Menu, Sparkles } from 'lucide-react'
import { SearchBar } from '@/components/SearchBar'
import { ItemImage } from '@/components/ItemImage'
import { api } from '@/api/client'
import type { HistoryItem, RandomItem, Suggestion, User } from '@/api/types'
import { useOpenMenu } from '@/components/layout/menu-context'
import { formatMoney } from '@/utils/format'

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

const PER_BATCH = 6
const MAX_ROWS = 100

/** Android 应用专用搜索页：56px 顶栏 + 搜索流 + 随机饰品（上拉自动加载，每次 3 行） */
export function AppSearchPage({ value, loading, user, examples, onChange, onSubmit, onSelect, onRecentSelect, onExampleSelect, onPickItem }: Props) {
  const openMenu = useOpenMenu()
  const [items, setItems] = useState<RandomItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const idsRef = useRef<string[]>([])
  const busyRef = useRef(false)
  const startedRef = useRef(false)
  const countRef = useRef(0)
  const lastLoadRef = useRef(0)

  const loadBatch = useCallback(async () => {
    if (busyRef.current) return
    if (idsRef.current.length >= MAX_ROWS * 2) return
    busyRef.current = true
    lastLoadRef.current = Date.now()
    setBusy(true)
    setError('')
    try {
      const next = await api.randomItems(PER_BATCH, idsRef.current)
      idsRef.current = [...idsRef.current, ...next.map((item) => item.id)]
      countRef.current += next.length
      setItems((prev) => [...prev, ...next])
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '随机饰品加载失败')
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }, [])

  // 首屏一批
  useEffect(() => {
    if (startedRef.current) return
    startedRef.current = true
    void loadBatch()
  }, [loadBatch])

  // 上拉到底自动续 3 行（只在用户真正滚动时触发）
  useEffect(() => {
    const onScroll = () => {
      if (countRef.current === 0) return
      if (Date.now() - lastLoadRef.current < 1200) return
      const bottom = window.innerHeight + window.scrollY
      if (bottom >= document.documentElement.scrollHeight - 320) void loadBatch()
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [loadBatch])

  return (
    <div className="app-page-in flex min-h-[100dvh] flex-col bg-background">
      <header className="sticky top-0 z-30 border-b border-border bg-surface pt-[max(env(safe-area-inset-top),1.75rem)]">
        <div className="flex h-14 items-center gap-3 px-5">
          <button type="button" onClick={openMenu} aria-label="打开菜单" className="inline-flex size-[34px] shrink-0 items-center justify-center rounded-[10px] border border-border bg-surface-elevated">
            <Menu className="size-4" />
          </button>
          <div className="flex min-w-0 items-center gap-3">
            <span className="inline-flex size-[34px] shrink-0 items-center justify-center rounded-[10px] bg-primary text-primary-foreground">
              <BarChart3 className="size-4" />
            </span>
            <span className="truncate text-[15px] font-semibold">CS2饰品哨兵</span>
          </div>
        </div>
      </header>

      <main className="flex flex-1 flex-col gap-6 px-5 pt-6">
        <section className="flex flex-col gap-1.5">
          <div className="flex items-center gap-1.5 text-primary">
            <Sparkles className="size-3.5" />
            <span className="text-[11px] font-medium tracking-wider">CS2 MARKET SEARCH</span>
          </div>
          <h1 className="text-[28px] leading-[34px] font-semibold tracking-[-0.6px]">找一件饰品</h1>
          <p className="text-[13px] leading-5 text-muted-foreground">五平台实时比价 · 历史走势 · AI 解读</p>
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
            autoFocus={false}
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
          <h2 className="text-sm font-semibold">随机饰品</h2>
          {error && <p className="text-xs text-destructive">{error}</p>}
          <div className="grid grid-cols-2 gap-3">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onPickItem(item.name, item.market_hash_name)}
                className="flex min-w-0 flex-col gap-2 rounded-2xl border border-border bg-surface p-3 text-left transition-all duration-200 active:scale-[0.98] active:border-primary"
              >
                <ItemImage src={item.image_url} alt={item.base_name} frameClassName="aspect-[4/3] w-full rounded" />
                <span className="line-clamp-1 text-[12px] leading-4">{item.base_name}</span>
                <span className="text-[13px] font-semibold tabular-nums text-primary">
                  {item.lowest_price != null ? `¥${formatMoney(item.lowest_price)}` : '—'}
                </span>
              </button>
            ))}
            {busy && Array.from({ length: items.length ? 2 : 6 }).map((_, index) => (
              <div key={index} className="aspect-[3/4] animate-pulse rounded-2xl border border-border bg-surface-elevated" />
            ))}
          </div>
          <div aria-hidden="true" className="h-8" />
        </section>
      </main>
    </div>
  )
}
