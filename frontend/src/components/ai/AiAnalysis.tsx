import { AlertCircle, Bot, Sparkles } from 'lucide-react'
import type { AiReport } from '@/api/types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

interface Props { report?: AiReport; loading: boolean; onRequest: () => void }

export function AiAnalysis({ report, loading, onRequest }: Props) {
  const status = report?.status || 'not_requested'
  return (
    <aside aria-labelledby="ai-analysis-title" className="flex min-h-[300px] min-w-0 flex-col border border-border bg-surface sm:min-h-[340px] lg:max-h-[592px] lg:min-h-0 lg:overflow-hidden">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-4 py-3">
        <Bot className="size-4 text-ai-accent" /><h2 id="ai-analysis-title" className="text-sm font-semibold">AI 判断</h2>
        <Badge variant="secondary" className="ml-auto text-[10px] font-normal">源自 {report?.provider || 'DeepSeek'}</Badge>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">
        {loading && <div className="space-y-3" aria-label="AI 正在分析"><Skeleton className="h-5 w-2/3" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-11/12" /><Skeleton className="h-4 w-4/5" /></div>}
        {!loading && status === 'ok' && report?.content && <div className="whitespace-pre-wrap text-sm leading-7 text-card-foreground">{report.content}</div>}
        {!loading && status === 'not_requested' && (
          <div className="flex h-full min-h-48 flex-col items-start justify-center sm:min-h-56">
            <div className="mb-4 flex size-9 items-center justify-center rounded-md border border-ai-accent/25 bg-ai-accent/8 text-ai-accent"><Sparkles className="size-4" /></div>
            <div className="font-medium">生成市场解读</div>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">使用现有后端 AI 服务分析当前趋势、风险与操作建议。</p>
            <Button className="mt-4" onClick={onRequest}><Sparkles />使用 AI 分析</Button>
          </div>
        )}
        {!loading && status !== 'not_requested' && !(status === 'ok' && report?.content) && (
          <Alert variant="destructive"><AlertCircle /><AlertTitle>AI 报告暂不可用</AlertTitle><AlertDescription>{status === 'unavailable' ? '后端 AI 未配置，基础市场数据仍可正常使用。' : report?.error || '请稍后重试。'}</AlertDescription></Alert>
        )}
      </div>
      <div className="shrink-0 border-t border-border px-4 py-2 text-[10px] leading-4 text-muted-foreground">基于当前市场快照生成，仅作为辅助判断。</div>
    </aside>
  )
}
