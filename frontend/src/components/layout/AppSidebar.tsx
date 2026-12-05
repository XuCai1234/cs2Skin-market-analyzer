import {
  BarChart3,
  CircleHelp,
  History,
  LogIn,
  LogOut,
  Radar,
  Search,
  Settings,
  Sparkles,
  Bookmark,
  UserPlus,
} from 'lucide-react'
import type { User } from '@/api/types'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { APP_SHELL, AUTH_ENABLED } from '@/lib/env'

interface Props {
  user: User | null
  activeView: 'search' | 'market' | 'opportunities' | 'valve'
  mobile?: boolean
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
  onNavigate?: () => void
}

const navItemClass = 'group relative flex h-9 w-full items-center gap-2.5 rounded-md px-2.5 text-sm text-muted-foreground transition-colors duration-200 hover:bg-sidebar-accent/70 hover:text-sidebar-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring/50'

export function AppSidebar({
  user,
  activeView,
  mobile = false,
  onOpenHistory,
  onOpenFavorites,
  onOpenSearch,
  onOpenMarket,
  onOpenOpportunities,
  onOpenValve,
  onOpenSettings,
  onOpenHelp,
  onOpenLogin,
  onOpenRegister,
  onLogout,
  onNavigate,
}: Props) {
  const activeClass = 'bg-sidebar-accent text-sidebar-foreground before:absolute before:inset-y-2 before:left-0 before:w-px before:bg-primary'

  return (
    <aside className={cn(
      'flex h-full w-full flex-col bg-sidebar text-sidebar-foreground',
      !mobile && 'fixed inset-y-0 left-0 z-40 hidden w-52 border-r border-sidebar-border lg:flex',
    )}>
      <div className="flex h-14 items-center gap-2 border-b border-sidebar-border px-3">
        <div className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
          <BarChart3 className="size-3.5" />
        </div>
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold tracking-tight">CS2饰品哨兵</div>
          <div className="truncate text-[10px] text-muted-foreground">CS2 MARKET TERMINAL</div>
        </div>
      </div>

      <nav className="flex-1 space-y-1 p-2" aria-label="主要导航">
        <a
          href="#result"
          className={cn(navItemClass, activeView === 'market' && activeClass)}
          onClick={(event) => {
            event.preventDefault()
            onOpenMarket()
            onNavigate?.()
          }}
        >
          <BarChart3 className="size-4" />行情
        </a>
        <a
          href="#search"
          className={cn(navItemClass, activeView === 'search' && activeClass)}
          onClick={(event) => {
            event.preventDefault()
            onOpenSearch()
            onNavigate?.()
          }}
        >
          <Search className="size-4" />饰品搜索
        </a>
        <button className={cn(navItemClass, activeView === 'opportunities' && activeClass)} type="button" onClick={() => { onOpenOpportunities(); onNavigate?.() }}>
          <Sparkles className="size-4" />市场机会
        </button>
        <button className={cn(navItemClass, activeView === 'valve' && activeClass)} type="button" onClick={() => { onOpenValve(); onNavigate?.() }}>
          <Radar className="size-4" />V社动向
        </button>
        {/* 安卓独立应用不提供账号体系，收藏/历史依赖登录态，故隐藏 */}
        {AUTH_ENABLED && !APP_SHELL && (
          <>
            <button className={navItemClass} type="button" onClick={() => { onOpenFavorites(); onNavigate?.() }}>
              <Bookmark className="size-4" />收藏
            </button>
            <button className={navItemClass} type="button" onClick={() => { onOpenHistory(); onNavigate?.() }}>
              <History className="size-4" />历史
            </button>
          </>
        )}
      </nav>

      <div className="space-y-1 border-t border-sidebar-border p-2">
        <button className={navItemClass} type="button" onClick={() => { onOpenSettings(); onNavigate?.() }}>
          <Settings className="size-4" />设置
        </button>
        <button className={navItemClass} type="button" onClick={() => { onOpenHelp(); onNavigate?.() }}>
          <CircleHelp className="size-4" />帮助
        </button>
      </div>

      {AUTH_ENABLED && !APP_SHELL && <div className="border-t border-sidebar-border p-2">
        {user ? (
          <div className="flex items-center gap-2 rounded-md px-2 py-1.5">
            <Avatar size="sm">
              <AvatarFallback>{user.username.slice(0, 1).toUpperCase()}</AvatarFallback>
            </Avatar>
            <div className="min-w-0 flex-1">
              <div className="truncate text-xs font-medium">{user.username}</div>
              <div className="text-[10px] text-muted-foreground">已登录</div>
            </div>
            <Button variant="ghost" size="icon-xs" aria-label="退出登录" onClick={onLogout}>
              <LogOut className="size-3.5" />
            </Button>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-1.5">
            <Button variant="ghost" size="sm" onClick={onOpenLogin}>
              <LogIn />登录
            </Button>
            <Button variant="outline" size="sm" onClick={onOpenRegister}>
              <UserPlus />注册
            </Button>
          </div>
        )}
      </div>}
    </aside>
  )
}
