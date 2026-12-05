import { useState } from 'react'
import { AlertCircle, Bot, KeyRound, Sparkles } from 'lucide-react'
import type { AiReport } from '@/api/types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { MarkdownLite } from './MarkdownLite'

interface Props { report?: AiReport; loading: boolean; onRequest: (personalKey?: string) => void }

export function AiAnalysis({ report, loading, onRequest }: Props) {
  const [personalKey, setPersonalKey] = useState('')
  const status = report?.status || 'not_requested'
  return (
    <aside aria-labelledby="ai-analysis-title" className="flex min-h-[300px] min-w-0 flex-col border border-border bg-surface sm:min-h-[340px] lg:max-h-[592px] lg:min-h-0 lg:overflow-hidden">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-4 py-3">
        <Bot className="size-4 text-ai-accent" /><h2 id="ai-analysis-title" className="text-sm font-semibold">AI 判断</h2>
        <Badge variant="secondary" className="ml-auto text-[10px] font-normal">源自 {report?.provider || 'DeepSeek'}</Badge>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {loading && <div className="space-y-3" aria-label="AI 正在分析"><Skeleton className="h-5 w-2/3" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-11/12" /><Skeleton className="h-4 w-4/5" /></div>}
        {!loading && status === 'ok' && report?.content && <MarkdownLite content={report.content} />}
        {!loading && status === 'not_requested' && (
          <div className="flex h-full min-h-48 flex-col items-start justify-center sm:min-h-56">
            <div className="mb-4 flex size-9 items-center justify-center rounded-md border border-ai-accent/25 bg-ai-accent/8 text-ai-accent"><Sparkles className="size-4" /></div>
            <div className="font-medium">生成市场解读</div>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">使用现有后端 AI 服务分析当前趋势、风险与操作建议。</p>
            <Button className="mt-4" onClick={() => onRequest()}><Sparkles />使用 AI 分析</Button>
          </div>
        )}
        {!loading && status === 'quota_exceeded' && (
          <div className="space-y-4">
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>今日免费额度已用完</AlertTitle>
              <AlertDescription>{report?.error || '可使用自己的 DeepSeek API Key 继续分析。'}</AlertDescription>
            </Alert>
            <label className="grid gap-2 text-sm">
              <span className="flex items-center gap-1.5 font-medium"><KeyRound className="size-4" />个人 DeepSeek API Key</span>
              <Input
                type="password"
                value={personalKey}
                onChange={(event) => setPersonalKey(event.target.value)}
                autoComplete="off"
                placeholder="sk-..."
              />
            </label>
            <p className="text-xs leading-5 text-muted-foreground">仅用于本次 HTTPS 请求，不保存到数据库或浏览器存储。</p>
            <Button disabled={!personalKey.trim()} onClick={() => onRequest(personalKey.trim())}>
              <Sparkles />使用个人 Key 分析
            </Button>
          </div>
        )}
        {!loading && status !== 'not_requested' && status !== 'quota_exceeded' && !(status === 'ok' && report?.content) && (
          <Alert variant="destructive"><AlertCircle /><AlertTitle>AI 报告暂不可用</AlertTitle><AlertDescription>{status === 'unavailable' ? '后端 AI 未配置，基础市场数据仍可正常使用。' : report?.error || '请稍后重试。'}</AlertDescription></Alert>
        )}
      </div>
      <div className="shrink-0 border-t border-border px-4 py-2 text-[10px] leading-4 text-muted-foreground">
        {report?.quota
          ? `今日免费额度：${report.quota.remaining} / ${report.quota.daily_limit}${report.cached ? ' · 已使用缓存' : ''}`
          : '基于当前市场快照生成，仅作为辅助判断。'}
      </div>
    </aside>
  )
}
