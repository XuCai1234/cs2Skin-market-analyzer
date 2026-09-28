import { useState, type ReactNode } from 'react'
import {
  AlertTriangle,
  BarChart3,
  Bot,
  CircleHelp,
  Database,
  RotateCcw,
  KeyRound,
  Settings,
  Trash2,
} from 'lucide-react'
import type { User } from '@/api/types'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import {
  DEFAULT_PREFERENCES,
  type AiLength,
  type AiPerspective,
  type TrendRange,
  type UserPreferences,
} from '@/preferences'
import { formatError } from '@/utils/format'
import { cn } from '@/lib/utils'

interface SettingsSheetProps {
  open: boolean
  user: User | null
  preferences: UserPreferences
  onOpenChange: (open: boolean) => void
  onPreferencesChange: (preferences: UserPreferences) => void
  onClearHistory: () => Promise<void>
  onChangePassword: () => void
}

function Toggle({ checked, label, onChange }: {
  checked: boolean
  label: string
  onChange: (checked: boolean) => void
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={cn(
        'relative h-5 w-9 shrink-0 rounded-full border transition-colors focus-visible:ring-2 focus-visible:ring-ring',
        checked ? 'border-primary bg-primary' : 'border-input bg-muted',
      )}
    >
      <span className={cn(
        'absolute top-0.5 left-0.5 size-4 rounded-full bg-white shadow-sm transition-transform',
        checked ? 'translate-x-4' : 'translate-x-0',
      )} />
    </button>
  )
}

function SettingRow({ title, detail, children }: {
  title: ReactNode
  detail: string
  children: ReactNode
}) {
  return (
    <div className="flex items-start justify-between gap-4 py-3">
      <div>
        <div className="text-sm font-medium text-foreground">{title}</div>
        <div className="mt-1 text-xs leading-5 text-muted-foreground">{detail}</div>
      </div>
      {children}
    </div>
  )
}

export function SettingsSheet({
  open,
  user,
  preferences,
  onOpenChange,
  onPreferencesChange,
  onClearHistory,
  onChangePassword,
}: SettingsSheetProps) {
  const [clearing, setClearing] = useState(false)
  const [message, setMessage] = useState('')

  function update(next: Partial<UserPreferences>) {
    setMessage('')
    onPreferencesChange({ ...preferences, ...next })
  }

  async function clearHistory() {
    if (!user || !window.confirm('确定清空当前账户的全部搜索历史吗？此操作无法撤销。')) return
    setClearing(true)
    setMessage('')
    try {
      await onClearHistory()
      setMessage('搜索历史已清空。')
    } catch (error) {
      setMessage(formatError(error))
    } finally {
      setClearing(false)
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="w-full gap-0 p-0 sm:max-w-md">
        <SheetHeader className="border-b border-border px-5 py-4">
          <div className="flex items-center gap-2">
            <Settings className="size-4 text-primary" />
            <SheetTitle>设置</SheetTitle>
          </div>
          <SheetDescription>偏好仅保存在当前浏览器。</SheetDescription>
        </SheetHeader>
        <div className="flex-1 overflow-y-auto px-5 py-2">
          <section aria-labelledby="analysis-settings">
            <h2 id="analysis-settings" className="flex items-center gap-2 pt-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <Bot className="size-3.5" />分析
            </h2>
            <div className="py-3">
              <div className="text-sm font-medium text-foreground">AI 分析风格</div>
              <div className="mt-1 text-xs leading-5 text-muted-foreground">仅影响之后手动生成的报告，不会自动调用 AI。</div>
              <div className="mt-3 text-xs font-medium text-muted-foreground">报告篇幅</div>
              <div className="mt-2 grid grid-cols-2 gap-1.5" role="group" aria-label="AI 报告篇幅">
                {([['concise', '简洁'], ['detailed', '详细']] as const).map(([value, label]) => (
                  <Button
                    key={value}
                    type="button"
                    size="sm"
                    variant={preferences.aiLength === value ? 'default' : 'outline'}
                    onClick={() => update({ aiLength: value as AiLength })}
                  >
                    {label}
                  </Button>
                ))}
              </div>
              <div className="mt-3 text-xs font-medium text-muted-foreground">分析视角</div>
              <div className="mt-2 grid grid-cols-3 gap-1.5" role="group" aria-label="AI 分析视角">
                {([['balanced', '综合'], ['buyer', '买家'], ['seller', '卖家']] as const).map(([value, label]) => (
                  <Button
                    key={value}
                    type="button"
                    size="sm"
                    variant={preferences.aiPerspective === value ? 'default' : 'outline'}
                    onClick={() => update({ aiPerspective: value as AiPerspective })}
                  >
                    {label}
                  </Button>
                ))}
              </div>
            </div>
          </section>

          <section aria-labelledby="chart-settings" className="border-t border-border">
            <h2 id="chart-settings" className="flex items-center gap-2 pt-4 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <BarChart3 className="size-3.5" />图表
            </h2>
            <div className="py-3">
              <div className="text-sm font-medium text-foreground">默认时间范围</div>
              <div className="mt-2 grid grid-cols-4 gap-1.5" role="group" aria-label="图表默认时间范围">
                {([[30, '30日'], [90, '90日'], [180, '半年'], [365, '一年']] as const).map(([value, label]) => (
                  <Button
                    key={value}
                    type="button"
                    size="sm"
                    variant={preferences.trendRange === value ? 'default' : 'outline'}
                    onClick={() => update({ trendRange: value as TrendRange })}
                  >
                    {label}
                  </Button>
                ))}
              </div>
            </div>
            <SettingRow
              title="显示在售数量"
              detail="将 SteamDT 实时快照中的全平台在售数量显示为右轴折线。"
            >
              <Toggle checked={preferences.showListingCount} label="显示在售数量" onChange={(showListingCount) => update({ showListingCount })} />
            </SettingRow>
          </section>

          <section aria-labelledby="data-settings" className="border-t border-border">
            <h2 id="data-settings" className="flex items-center gap-2 pt-4 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <Database className="size-3.5" />数据
            </h2>
            <SettingRow
              title="修改登录密码"
              detail={user ? `更新 ${user.username} 的登录密码。` : '登录后可修改密码。'}
            >
              <Button type="button" variant="outline" size="sm" disabled={!user} onClick={onChangePassword}>
                <KeyRound />修改
              </Button>
            </SettingRow>
            <SettingRow
              title="清空搜索历史"
              detail={user ? `仅删除 ${user.username} 的搜索历史，不影响收藏。` : '登录后可清空账户的搜索历史。'}
            >
              <Button type="button" variant="outline" size="sm" disabled={!user || clearing} onClick={() => void clearHistory()}>
                <Trash2 />{clearing ? '清空中' : '清空'}
              </Button>
            </SettingRow>
            {message && <p role="status" className="pb-3 text-xs text-muted-foreground">{message}</p>}
          </section>
        </div>
        <div className="border-t border-border p-4">
          <Button type="button" variant="ghost" className="w-full" onClick={() => onPreferencesChange(DEFAULT_PREFERENCES)}>
            <RotateCcw />恢复默认设置
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  )
}

const HELP_SECTIONS = [
  {
    title: '快速入门',
    content: '输入饰品名称并选择具体磨损。结果页会展示当前价格、跨平台报价、价格趋势和风险指标；AI 解读按需生成，也可在设置中自动开启。',
  },
  {
    title: '指标说明',
    content: '折扣率用于比较当前价与 Steam 参考价；供需比反映挂单结构；流动性衡量成交便利程度；波动率越高，短期价格不确定性通常越大。',
  },
  {
    title: '数据来源',
    content: '当前行情来自悠悠有品与 SteamDT 等已配置数据源。历史行情会在首次查询后同步；数据不足、平台限流或接口异常时，页面会明确显示状态。',
  },
  {
    title: '常见问题',
    content: '搜索不到时请尝试更短的饰品名称；价格不同步可稍后重试；AI 不可用通常是服务未配置、额度不足或网络异常；历史同步失败可在趋势卡片中重试。',
  },
] as const

export function HelpSheet({ open, onOpenChange }: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="w-full gap-0 p-0 sm:max-w-md">
        <SheetHeader className="border-b border-border px-5 py-4">
          <div className="flex items-center gap-2">
            <CircleHelp className="size-4 text-primary" />
            <SheetTitle>帮助</SheetTitle>
          </div>
          <SheetDescription>了解行情、指标和数据限制。</SheetDescription>
        </SheetHeader>
        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {HELP_SECTIONS.map((section, index) => (
            <section key={section.title} className="border border-border bg-surface p-4" aria-labelledby={`help-${index}`}>
              <h2 id={`help-${index}`} className="text-sm font-semibold text-foreground">{section.title}</h2>
              <p className="mt-2 text-xs leading-5 text-muted-foreground">{section.content}</p>
            </section>
          ))}
          <section className="border border-warning/30 bg-warning/5 p-4" aria-labelledby="risk-notice">
            <h2 id="risk-notice" className="flex items-center gap-2 text-sm font-semibold text-warning">
              <AlertTriangle className="size-4" />风险提示
            </h2>
            <p className="mt-2 text-xs leading-5 text-muted-foreground">
              本站数据与 AI 输出仅供信息参考，不构成投资、交易或购买建议。实际收益还会受到平台手续费、提现费用、流动性和市场规则变化影响。
            </p>
          </section>
        </div>
      </SheetContent>
    </Sheet>
  )
}
