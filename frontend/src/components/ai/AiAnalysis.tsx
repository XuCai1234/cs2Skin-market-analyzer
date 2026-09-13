import { AlertCircle, Bot, Sparkles } from 'lucide-react'
import type { AiReport } from '@/api/types'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

interface Props {
  report?: AiReport
  loading: boolean
  onRequest: () => void
}

export function AiAnalysis({ report, loading, onRequest }: Props) {
  if (!report) return null

  return (
    <section aria-labelledby="ai-analysis-title">
      <Card className="border-primary/20 bg-card/90 shadow-sm">
        <CardHeader>
          <div className="flex items-center gap-2">
            <div className="flex size-8 items-center justify-center rounded-lg bg-primary/12 text-primary">
              <Bot className="size-4" />
            </div>
            <CardTitle id="ai-analysis-title">AI 市场分析</CardTitle>
            <Badge variant="secondary" className="ml-auto">DEEPSEEK</Badge>
          </div>
          <CardDescription>基于当前市场快照生成，仅作为辅助判断</CardDescription>
        </CardHeader>
        <CardContent>
          {loading && (
            <div className="space-y-3" aria-label="AI 正在分析">
              <Skeleton className="h-4 w-4/5" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-11/12" />
              <Skeleton className="h-4 w-3/5" />
            </div>
          )}

          {!loading && report.status === 'ok' && report.content && (
            <div className="whitespace-pre-wrap text-sm leading-7 text-card-foreground">
              {report.content}
            </div>
          )}

          {!loading && report.status === 'not_requested' && (
            <div className="flex flex-col items-start justify-between gap-4 rounded-lg border bg-muted/35 p-4 sm:flex-row sm:items-center">
              <div>
                <div className="font-medium">需要更进一步的市场解读？</div>
                <div className="mt-1 text-sm text-muted-foreground">
                  使用现有后端 AI 服务分析趋势、风险和操作建议。
                </div>
              </div>
              <Button onClick={onRequest}><Sparkles />使用 AI 分析</Button>
            </div>
          )}

          {!loading && (report.status !== 'not_requested' && !(report.status === 'ok' && report.content)) && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>AI 报告暂不可用</AlertTitle>
              <AlertDescription>
                {report.status === 'unavailable'
                  ? '后端 AI 未配置，基础市场数据仍可正常使用。'
                  : report.error || '请稍后重试。'}
              </AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
