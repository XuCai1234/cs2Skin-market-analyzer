import { useEffect, useState, type ReactNode } from 'react'
import { AppHeader } from './AppHeader'
import { AppSidebar } from './AppSidebar'
import { MobileTabBar } from './MobileTabBar'
import { APP_SHELL } from '@/lib/env'
import type { User } from '@/api/types'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { cn } from '@/lib/utils'
import { MenuContext } from './menu-context'

interface Props {
  user: User | null
  children: ReactNode
  headerSearch?: ReactNode
  activeView: 'search' | 'market' | 'opportunities' | 'valve'
  /** App 壳的页面自带 56px 上下文栏时使用：不渲染全局 header/footer/内边距 */
  bare?: boolean
  onOpenHistory: () => void
  onOpenFavorites: () => void
  onOpenSearch: () => void
  onOpenMarket: () => void
  onOpenOpportunities: () => void
  onOpenValve: () => void
  onOpenSettings: () => void
  onOpenHelp: () => void
  onOpenLogin: () => void
  onOpenRegister: () => void
  onLogout: () => void
}

export function AppShell({ user, children, headerSearch, activeView, bare = false, ...actions }: Props) {
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    if (!APP_SHELL) return
    window.scrollTo({ top: 0, left: 0 })
  }, [activeView])
  const sidebarProps = {
    user,
    activeView,
    ...actions,
  }

  return (
    <MenuContext.Provider value={() => setMobileOpen(true)}>
    <div className={cn(
      'min-h-screen bg-background text-foreground lg:pl-52',
      APP_SHELL && 'pb-[calc(3.75rem+env(safe-area-inset-bottom))] lg:pb-0',
    )}>
      <AppSidebar {...sidebarProps} />
      {!bare && <AppHeader
        user={user}
        search={headerSearch}
        onOpenMenu={() => setMobileOpen(true)}
        {...actions}
      />}
      {bare ? children : <div className="flex min-h-[calc(100vh-3.5rem)] flex-col">
        <main className={cn('flex w-full flex-1 flex-col gap-4 px-3 py-3 sm:px-4 lg:px-5 lg:py-4 xl:px-6', APP_SHELL && 'px-5 pt-4 pb-24')}>
          {APP_SHELL
            ? <div key={activeView} className="app-view-in flex w-full flex-1 flex-col gap-4">{children}</div>
            : children}
        </main>
        <footer className="flex flex-wrap items-center justify-center gap-x-1 border-t border-border/70 px-4 py-3 text-center text-[11px] leading-4 text-muted-foreground">
          <span>© 2026 CS2饰品哨兵 ·</span>
          <a
            href="https://beian.miit.gov.cn/"
            target="_blank"
            rel="noopener noreferrer"
            className="transition-colors hover:text-foreground"
          >
            闽ICP备2026037252号-1
          </a>
        </footer>
      </div>}

      {APP_SHELL && <MobileTabBar
        activeView={activeView}
        onOpenSearch={actions.onOpenSearch}
        onOpenMarket={actions.onOpenMarket}
        onOpenOpportunities={actions.onOpenOpportunities}
        onOpenValve={actions.onOpenValve}
        onOpenMenu={() => setMobileOpen(true)}
      />}

      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-[280px] gap-0 p-0 sm:max-w-[280px]" showCloseButton={false}>
          <SheetHeader className="sr-only">
            <SheetTitle>应用导航</SheetTitle>
            <SheetDescription>访问行情、搜索、收藏和历史</SheetDescription>
          </SheetHeader>
          <AppSidebar {...sidebarProps} mobile onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>
    </div>
    </MenuContext.Provider>
  )
}
