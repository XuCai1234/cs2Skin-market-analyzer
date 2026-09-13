import type { ReactNode } from 'react'
import { AppHeader } from './AppHeader'
import type { User } from '@/api/types'

interface Props {
  user: User | null
  children: ReactNode
  onOpenHistory: () => void
  onOpenFavorites: () => void
  onOpenLogin: () => void
  onOpenRegister: () => void
  onLogout: () => void
}

export function AppShell({ user, children, ...actions }: Props) {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <AppHeader user={user} {...actions} />
      <main className="mx-auto flex w-full max-w-[1180px] flex-col gap-5 px-4 py-6 sm:px-6 lg:py-8">
        {children}
      </main>
      <footer className="mx-auto max-w-[980px] px-6 py-8 text-center text-xs leading-5 text-muted-foreground">
        免责声明：本报告由 AI 基于当前可获取的市场数据自动生成，仅用于信息参考，不构成投资、交易或购买建议。CS2 饰品价格受市场供需、平台规则、手续费、流动性及突发事件影响，可能出现较大波动。请结合自身判断谨慎决策，相关风险由用户自行承担。
      </footer>
    </div>
  )
}
