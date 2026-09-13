import type { Analysis, User, WearOption } from '@/api/types'
import { MarketOverview } from './market/MarketOverview'
import { PlatformComparison } from './market/PlatformComparison'
import { ProductHeader } from './market/ProductHeader'
import { TrendChart } from './TrendChart'

interface Props {
  analysis: Analysis
  user: User | null
  wears: WearOption[]
  selectedHash: string
  favorited: boolean
  favoriteBusy: boolean
  onWearSelect: (wear: WearOption) => void
  onToggleFavorite: () => void
  onRetrySync: () => void
}

export function AnalysisResults({
  analysis,
  user,
  wears,
  selectedHash,
  favorited,
  favoriteBusy,
  onWearSelect,
  onToggleFavorite,
  onRetrySync,
}: Props) {
  return (
    <div className="space-y-5">
      <ProductHeader
        analysis={analysis}
        user={user}
        wears={wears}
        selectedHash={selectedHash}
        favorited={favorited}
        favoriteBusy={favoriteBusy}
        onWearSelect={onWearSelect}
        onToggleFavorite={onToggleFavorite}
      />
      <MarketOverview analysis={analysis} />
      {analysis.trend_data.length > 0 && (
        <TrendChart
          points={analysis.trend_data}
          sync={analysis.history_sync}
          onRetrySync={onRetrySync}
        />
      )}
      <PlatformComparison prices={analysis.platform_prices} />
    </div>
  )
}
