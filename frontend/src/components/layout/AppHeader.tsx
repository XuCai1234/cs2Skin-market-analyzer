import { Menu } from 'lucide-react'
import type { ReactNode } from 'react'
import type { User } from '@/api/types'
import { Button } from '@/components/ui/button'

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
  return (
    <header className="sticky top-0 z-30 border-b border-border/70 bg-background/94 backdrop-blur-md">
      <div className="flex h-14 items-center gap-2 px-3 sm:px-4 lg:px-5 xl:px-6">
        <Button variant="ghost" size="icon" className="lg:hidden" aria-label="打开导航" onClick={onOpenMenu}>
          <Menu />
        </Button>
        <div className="min-w-0 flex-1 lg:max-w-2xl">
          {search || (
            <div className="hidden text-xs text-muted-foreground sm:block">
              CS2 饰品行情终端
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
