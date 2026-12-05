import { AlertCircle, Sparkles } from 'lucide-react'
import type { AiReport } from '@/api/types'
import { MarkdownLite } from '@/components/ai/MarkdownLite'

/** Android 应用专用：AI 解读面板 */
export function AppAiPanel({ report, loading, onRequest }: { report?: AiReport; loading: boolean; onRequest: (personalKey?: string) => void }) {
  const status = report?.status || 'not_requested'
  if (loading) {
    return (
      <div className="space-y-2 rounded-2xl border border-border bg-surface p-4">
        {[0, 1, 2, 3].map((index) => <div key={index} className="h-3 animate-pulse rounded bg-muted" style={{ width: `${90 - index * 12}%` }} />)}
      </div>
    )
  }
  if (status === 'ok' && report?.content) {
    return (
      <div className="rounded-2xl border border-border bg-surface p-4">
        <div className="mb-2 flex items-center gap-1.5">
          <Sparkles className="size-4 text-ai-accent" />
          <span className="text-sm font-semibold">AI 解读</span>
          <span className="ml-auto text-[10px] text-muted-foreground">{report.provider || 'DeepSeek'}</span>
        </div>
        <MarkdownLite content={report.content} />
      </div>
    )
  }
  if (status === 'not_requested') {
    return (
      <div className="flex flex-col items-start gap-2 rounded-2xl border border-border bg-surface p-4">
        <Sparkles className="size-4 text-ai-accent" />
        <span className="text-sm font-semibold">生成市场解读</span>
        <p className="text-xs leading-5 text-muted-foreground">基于当前行情、风险与供需给出中文解读。</p>
        <button type="button" onClick={() => onRequest()} className="mt-1 inline-flex h-9 items-center gap-1.5 rounded-2xl bg-primary px-3 text-sm font-medium text-primary-foreground">
          <Sparkles className="size-4" />使用 AI 分析
        </button>
      </div>
    )
  }
  return (
    <div className="flex items-start gap-2 rounded-2xl border border-destructive/40 bg-surface p-4">
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="text-xs leading-5">
        <div className="font-medium">{status === 'quota_exceeded' ? '今日免费额度已用完' : 'AI 报告暂不可用'}</div>
        <p className="mt-1 text-muted-foreground">{report?.error || (status === 'unavailable' ? '后端 AI 未配置，基础行情仍可使用。' : '请稍后重试。')}</p>
      </div>
    </div>
  )
}
