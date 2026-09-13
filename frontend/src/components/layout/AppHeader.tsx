import { Clock3, History, LogOut, Search, Star, UserRound } from 'lucide-react'
import type { User } from '@/api/types'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Separator } from '@/components/ui/separator'

interface Props {
  user: User | null
  onOpenHistory: () => void
  onOpenFavorites: () => void
  onOpenLogin: () => void
  onOpenRegister: () => void
  onLogout: () => void
}

export function AppHeader({
  user,
  onOpenHistory,
  onOpenFavorites,
  onOpenLogin,
  onOpenRegister,
  onLogout,
}: Props) {
  return (
    <header className="sticky top-0 z-40 border-b bg-background/92 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-[1180px] items-center gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Search className="size-4.5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold tracking-tight">悠悠分析师</div>
            <div className="hidden text-[11px] text-muted-foreground sm:block">CS2 MARKET INTELLIGENCE</div>
          </div>
        </div>

        <Separator orientation="vertical" className="mx-1 hidden h-6 sm:block" />
        <div className="hidden items-center gap-1 text-xs text-muted-foreground md:flex">
          <Clock3 className="size-3.5" />
          实时行情与 AI 辅助分析
        </div>

        <nav className="ml-auto flex items-center gap-1.5">
          {user ? (
            <>
              <Button variant="ghost" size="sm" onClick={onOpenHistory}>
                <History data-icon="inline-start" />
                <span className="hidden sm:inline">历史</span>
              </Button>
              <Button variant="ghost" size="sm" onClick={onOpenFavorites}>
                <Star data-icon="inline-start" />
                <span className="hidden sm:inline">收藏</span>
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger
                  render={<Button variant="outline" size="sm" className="ml-1" />}
                >
                  <Avatar size="sm">
                    <AvatarFallback>{user.username.slice(0, 1).toUpperCase()}</AvatarFallback>
                  </Avatar>
                  <span className="hidden max-w-28 truncate sm:inline">{user.username}</span>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-44">
                  <DropdownMenuLabel>已登录账户</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={onOpenHistory}>
                    <History />历史记录
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={onOpenFavorites}>
                    <Star />我的收藏
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem variant="destructive" onClick={onLogout}>
                    <LogOut />退出登录
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </>
          ) : (
            <>
              <Button variant="ghost" size="sm" onClick={onOpenLogin}>
                <UserRound data-icon="inline-start" />
                登录
              </Button>
              <Button size="sm" onClick={onOpenRegister}>注册</Button>
            </>
          )}
        </nav>
      </div>
    </header>
  )
}
