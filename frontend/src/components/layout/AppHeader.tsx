import { BarChart3, Menu } from 'lucide-react'
import { APP_SHELL } from '@/lib/env'
import type { ReactNode } from 'react'
import type { User } from '@/api/types'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface Props {
  user: User | null
  search?: ReactNode
  onOpenMenu: () => void
  onOpenHistory: () => void
  onOpenFavorites: () => void
  onOpenLogin: () => void
  onOpenRegister: () => void
  onLogout: () => void
}

export function AppHeader({
  search,
  onOpenMenu,
}: Props) {
  if (APP_SHELL && !search) {
    return (
      <header className="sticky top-0 z-30 border-b border-border bg-surface pt-[max(env(safe-area-inset-top),1.75rem)]">
        <div className="flex h-14 items-center gap-3 px-5">
          <button
            type="button"
            onClick={onOpenMenu}
            aria-label="打开菜单"
            className="inline-flex size-[34px] shrink-0 items-center justify-center rounded-[10px] border border-border bg-surface-elevated"
          >
            <Menu className="size-4" />
          </button>
          <span className="inline-flex size-[34px] shrink-0 items-center justify-center rounded-[10px] bg-primary text-primary-foreground">
            <BarChart3 className="size-4" />
          </span>
          <span className="truncate text-[15px] font-semibold">CS2饰品哨兵</span>
        </div>
      </header>
    )
  }

  return (
    <header className={cn(
      'sticky top-0 z-30 border-b border-border/70 bg-background/94 backdrop-blur-md',
      APP_SHELL && 'pt-[max(env(safe-area-inset-top),1.75rem)]',
    )}>
      <div className="flex h-14 items-center gap-2 px-3 sm:px-4 lg:px-5 xl:px-6">
        <Button variant="ghost" size="icon" className="lg:hidden" aria-label="打开导航" onClick={onOpenMenu}>
          <Menu />
        </Button>
        <div className="min-w-0 flex-1 lg:max-w-2xl">
          {search || (APP_SHELL ? (
            <>
              <div className="flex items-center gap-2 lg:hidden">
                <div className="flex size-6 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground">
                  <BarChart3 className="size-3.5" />
                </div>
                <span className="truncate text-sm font-semibold tracking-tight">CS2饰品哨兵</span>
              </div>
              <div className="hidden text-xs text-muted-foreground lg:block">
                CS2 饰品行情终端
              </div>
            </>
          ) : (
            <div className="hidden text-xs text-muted-foreground sm:block">
              CS2 饰品行情终端
            </div>
          ))}
        </div>
      </div>
    </header>
  )
}
