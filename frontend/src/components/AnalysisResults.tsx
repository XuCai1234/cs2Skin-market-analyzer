import type { Analysis, User, WearOption } from '@/api/types'
import { AiAnalysis } from './ai/AiAnalysis'
import { MarketOverview } from './market/MarketOverview'
import { PlatformComparison } from './market/PlatformComparison'
import { ProductHeader } from './market/ProductHeader'
import { TrendChart } from './TrendChart'
import { cn } from '@/lib/utils'
import type { TrendRange } from '@/preferences'

interface Props { analysis: Analysis; user: User | null; wears: WearOption[]; selectedHash: string; favorited: boolean; favoriteBusy: boolean; aiLoading: boolean; trendRange: TrendRange; showListingCount: boolean; onWearSelect: (wear: WearOption) => void; onToggleFavorite: () => void; onRetrySync: () => void; onRequestAi: (personalKey?: string) => void }

export function AnalysisResults({ analysis, user, wears, selectedHash, favorited, favoriteBusy, aiLoading, trendRange, showListingCount, onWearSelect, onToggleFavorite, onRetrySync, onRequestAi }: Props) {
  const showAi = Boolean(analysis.v5)
  return (
    <div className="overflow-hidden border-y border-border bg-background sm:rounded-lg sm:border">
      <ProductHeader analysis={analysis} user={user} wears={wears} selectedHash={selectedHash} favorited={favorited} favoriteBusy={favoriteBusy} onWearSelect={onWearSelect} onToggleFavorite={onToggleFavorite} />
      <MarketOverview analysis={analysis} />
      <div className="grid gap-3 p-3 lg:grid-cols-12 lg:items-start">
        {analysis.trend_data.length > 0 && <div className={cn('min-w-0', showAi ? 'lg:col-span-8 xl:col-span-9' : 'lg:col-span-12')}><TrendChart key={trendRange} points={analysis.trend_data} sync={analysis.history_sync} onRetrySync={onRetrySync} defaultRange={trendRange} showListingCount={showListingCount} /></div>}
        {showAi && <div className={cn('min-w-0', analysis.trend_data.length > 0 ? 'lg:col-span-4 xl:col-span-3' : 'lg:col-span-12')}><AiAnalysis report={analysis.ai_report} loading={aiLoading} onRequest={onRequestAi} /></div>}
      </div>
      <div className="border-t border-border p-3"><PlatformComparison prices={analysis.platform_prices} /></div>
    </div>
  )
}
