import { BarChart3, LayoutGrid, Radar, Search, Sparkles } from 'lucide-react'
import { cn } from '@/lib/utils'

type View = 'search' | 'market' | 'opportunities' | 'valve'

interface Props {
  activeView: View
  onOpenSearch: () => void
  onOpenMarket: () => void
  onOpenOpportunities: () => void
  onOpenValve: () => void
  onOpenMenu: () => void
}

const itemClass = 'flex flex-1 flex-col items-center justify-center gap-1 py-1.5 text-[10px] font-medium text-muted-foreground transition-all duration-200 active:scale-95'

export function MobileTabBar({
  activeView,
  onOpenSearch,
  onOpenMarket,
  onOpenOpportunities,
  onOpenValve,
  onOpenMenu,
}: Props) {
  const items = [
    { key: 'search', label: '搜索', icon: Search, onClick: onOpenSearch },
    { key: 'market', label: '行情', icon: BarChart3, onClick: onOpenMarket },
    { key: 'opportunities', label: '机会', icon: Sparkles, onClick: onOpenOpportunities },
    { key: 'valve', label: 'V社', icon: Radar, onClick: onOpenValve },
  ] as const

  return (
    <nav
      aria-label="底部导航"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-border/80 bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md lg:hidden"
    >
      <div className="flex h-[60px] items-stretch px-1">
        {items.map(({ key, label, icon: Icon, onClick }) => (
          <button
            key={key}
            type="button"
            onClick={onClick}
            aria-current={activeView === key ? 'page' : undefined}
            className={cn(itemClass, activeView === key && 'text-primary')}
          >
            <Icon className="size-5" />
            <span>{label}</span>
          </button>
        ))}
        <button type="button" onClick={onOpenMenu} className={itemClass} aria-label="更多">
          <LayoutGrid className="size-5" />
          <span>更多</span>
        </button>
      </div>
    </nav>
  )
}
