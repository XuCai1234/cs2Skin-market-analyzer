import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AppHeader } from './AppHeader'
import { AppSidebar } from './AppSidebar'
import { MobileTabBar } from './MobileTabBar'
import { APP_SHELL } from '@/lib/env'
import type { User } from '@/api/types'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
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
  const scrollRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!APP_SHELL) return
    scrollRef.current?.scrollTo({ top: 0, left: 0 })
  }, [activeView])
  const sidebarProps = {
    user,
    activeView,
    ...actions,
  }

  if (APP_SHELL) {
    return (
      <MenuContext.Provider value={() => setMobileOpen(true)}>
        <div className="flex h-[100dvh] w-full flex-col overflow-hidden bg-background text-foreground">
          <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
            {bare ? children : (
              <>
                <AppHeader
                  user={user}
                  search={headerSearch}
                  onOpenMenu={() => setMobileOpen(true)}
                  {...actions}
                />
                <main className="flex w-full flex-col gap-4 px-5 pt-4 pb-6">
                  <div key={activeView} className="app-view-in flex w-full flex-col gap-4">{children}</div>
                </main>
                <footer className="flex flex-wrap items-center justify-center gap-x-1 border-t border-border/70 px-4 py-3 text-center text-[11px] leading-4 text-muted-foreground">
                  <span>© 2026 CS2饰品哨兵 ·</span>
                  <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer" className="transition-colors hover:text-foreground">
                    闽ICP备2026037252号-1
                  </a>
                </footer>
              </>
            )}
          </div>
          <MobileTabBar
            activeView={activeView}
            onOpenSearch={actions.onOpenSearch}
            onOpenMarket={actions.onOpenMarket}
            onOpenOpportunities={actions.onOpenOpportunities}
            onOpenValve={actions.onOpenValve}
            onOpenMenu={() => setMobileOpen(true)}
          />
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

  return (
    <MenuContext.Provider value={() => setMobileOpen(true)}>
    <div className="min-h-screen bg-background text-foreground lg:pl-52">
      <AppSidebar {...sidebarProps} />
      {!bare && <AppHeader
        user={user}
        search={headerSearch}
        onOpenMenu={() => setMobileOpen(true)}
        {...actions}
      />}
      {bare ? children : <div className="flex min-h-[calc(100vh-3.5rem)] flex-col">
        <main className="flex w-full flex-1 flex-col gap-4 px-3 py-3 sm:px-4 lg:px-5 lg:py-4 xl:px-6">
          {children}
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
