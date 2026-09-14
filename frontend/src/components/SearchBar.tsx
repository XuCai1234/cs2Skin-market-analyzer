import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { LoaderCircle, Search } from 'lucide-react'
import { api } from '@/api/client'
import type { Suggestion } from '@/api/types'
import { cn } from '@/lib/utils'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { formatMoney } from '@/utils/format'
import { ItemImage } from '@/components/ItemImage'

interface Props {
  value: string
  disabled: boolean
  onChange: (value: string) => void
  onSubmit: () => void
  onSelect: (item: Suggestion) => void
  compact?: boolean
  autoFocus?: boolean
}

function Highlight({ text, query }: { text: string; query: string }) {
  const index = text.toLocaleLowerCase().indexOf(query.toLocaleLowerCase())
  if (index < 0 || !query) return <>{text}</>
  return (
    <>
      {text.slice(0, index)}
      <mark className="rounded-sm bg-primary/18 px-0.5 text-primary">
        {text.slice(index, index + query.length)}
      </mark>
      {text.slice(index + query.length)}
    </>
  )
}

export function SearchBar({ value, disabled, onChange, onSubmit, onSelect, compact = false, autoFocus = true }: Props) {
  const [items, setItems] = useState<Suggestion[]>([])
  const [pendingKeyword, setPendingKeyword] = useState('')
  const [activeIndex, setActiveIndex] = useState(-1)
  const [open, setOpen] = useState(false)
  const wrapperRef = useRef<HTMLFormElement>(null)

  useEffect(() => {
    const keyword = pendingKeyword
    if (!keyword) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const suggestions = await api.suggest(keyword, controller.signal)
        setItems(suggestions)
        setActiveIndex(-1)
        setOpen(suggestions.length > 0)
      } catch (error) {
        if (!(error instanceof DOMException && error.name === 'AbortError')) {
          setItems([])
          setOpen(false)
        }
      }
    }, 300)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [pendingKeyword])

  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (!wrapperRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  function change(nextValue: string) {
    setPendingKeyword(nextValue.trim())
    if (!nextValue.trim()) {
      setItems([])
      setOpen(false)
    }
    onChange(nextValue)
  }

  function choose(item: Suggestion) {
    setPendingKeyword('')
    setItems([])
    setOpen(false)
    onSelect(item)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    setOpen(false)
    onSubmit()
  }

  function keyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setOpen(items.length > 0)
      setActiveIndex((current) => Math.min(current + 1, items.length - 1))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((current) => Math.max(current - 1, 0))
    } else if (event.key === 'Enter' && open && activeIndex >= 0) {
      event.preventDefault()
      choose(items[activeIndex])
    } else if (event.key === 'Escape') {
      setOpen(false)
    }
  }

  return (
    <form ref={wrapperRef} className="relative" role="search" autoComplete="off" onSubmit={submit}>
      <div className="flex gap-2">
        <div className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            autoFocus={autoFocus}
            value={value}
            onChange={(event) => change(event.target.value)}
            onKeyDown={keyDown}
            onFocus={() => setOpen(items.length > 0)}
            name="cs2-item-query"
            type="search"
            placeholder="例如：AWP | 毛细血管 (崭新出厂)"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            className={cn(
              'bg-surface pr-3 pl-10 text-sm shadow-none transition-colors focus-visible:bg-surface-elevated',
              compact ? 'h-9' : 'h-12 sm:text-base',
            )}
          />
        </div>
        <Button disabled={disabled || !value.trim()} type="submit" size={compact ? 'default' : 'lg'} className={cn(compact ? 'h-9' : 'h-12 px-5')}>
          {disabled ? <LoaderCircle className="animate-spin" /> : <Search />}
          <span className={cn('hidden sm:inline', compact && 'xl:inline')}>{disabled ? '分析中' : '开始分析'}</span>
          <span className="sm:hidden">分析</span>
        </Button>
      </div>

      {open && (
        <ul className="absolute top-full right-0 left-0 z-50 mt-2 max-h-[min(20rem,50vh)] overflow-y-auto overscroll-contain rounded-xl border bg-popover p-1.5 text-popover-foreground shadow-xl">
          {items.map((item, index) => (
            <li
              className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors hover:bg-accent data-[active=true]:bg-accent"
              data-active={index === activeIndex}
              key={`${item.hash_name}-${index}`}
              onMouseDown={(event) => {
                event.preventDefault()
                choose(item)
              }}
            >
              <ItemImage
                src={item.image_url}
                alt=""
                frameClassName="h-11 w-16 rounded-md border border-border/70"
              />
              <span className="min-w-0 flex-1 truncate font-medium">
                <Highlight text={item.name} query={value.trim()} />
              </span>
              {item.price > 0 && (
                <span className="shrink-0 tabular-nums text-foreground">¥{formatMoney(item.price)}</span>
              )}
              {Number(item.on_sale_count) > 0 && (
                <Badge variant="secondary" className="shrink-0 font-normal">
                  {item.on_sale_count} 在售
                </Badge>
              )}
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}
