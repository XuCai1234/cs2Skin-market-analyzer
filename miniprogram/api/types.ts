export interface WearOption {
  id: number
  name: string
  hash_name: string
  image_url?: string
}

export interface Suggestion {
  id: number
  name: string
  price: number
  steam_price: number
  hash_name: string
  image_url?: string
  on_sale_count: number | null
  on_lease_count: number | null
  wear_options: WearOption[]
}

export interface PlatformPrice {
  platform: string
  sell_price: number
  sell_count: number
  bidding_price: number
  bidding_count: number
}

export interface TrendPoint {
  localDate: string
  price: number | string
  listing_count?: number | null
  volume?: number | string | null
  source?: string
}

export interface HistorySyncStatus {
  status: 'not_requested' | 'queued' | 'running' | 'completed' | 'failed'
  available_days: number
  expected_points: number | null
  inserted_points: number
  error?: string | null
}

export interface Analysis {
  data_status: 'live' | 'cached'
  as_of: string | null
  name: string
  market_hash_name: string
  image_url?: string
  template_id: number
  current_price: number
  steam_price: number | null
  lowest_price: number | null
  discount_rate: number | null
  avg_price_7d: number | null
  avg_price_30d: number | null
  change_7d: number | null
  change_30d: number | null
  volatility: number | null
  sell_count: number
  buy_count: number
  supply_demand_ratio: number | null
  risk_level: string
  suggestion: string
  quant_score: number | null
  volume_24h?: number | null
  metrics: Record<string, unknown>
  platform_prices: PlatformPrice[]
  trend_data: TrendPoint[]
  history_sync?: HistorySyncStatus
}

export type OpportunityCategory = 'overall' | 'undervalued' | 'supply' | 'stable'

export interface Opportunity {
  name: string
  market_hash_name: string
  template_id: number
  image_url?: string
  score: number
  confidence: number
  eligible: boolean
  category: OpportunityCategory
  current_price: number | null
  change_90d: number | null
  change_365d: number | null
  price_percentile_365d: number | null
  risk_tags: string[]
  reasons: string[]
  trend: Array<{ date: string; price: number }>
}

export interface OpportunityList {
  as_of: string | null
  candidate_count: number
  valid_count: number
  total: number
  page: number
  page_size: number
  freshness: 'fresh' | 'stale' | 'empty' | 'unknown'
  items: Opportunity[]
}

export interface FavoriteItem {
  name: string
  market_hash_name: string
  template_id: number
  image_url?: string
  current_price: number | null
  saved_at: number
}
