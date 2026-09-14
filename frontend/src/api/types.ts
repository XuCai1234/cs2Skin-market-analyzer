export interface ApiEnvelope<T> {
  success: boolean
  data: T
  error?: string
}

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
  price_value?: number
  volume?: number | string | null
  source?: string
}

export interface HistorySync {
  status: 'queued' | 'running' | 'completed' | 'failed'
  inserted_points?: number
  expected_points?: number | null
  available_days?: number
}

export interface AiReport {
  status: 'ok' | 'not_requested' | 'unavailable' | 'error'
  content?: string | null
  provider?: string
  error?: string | null
}

export interface Analysis {
  name: string
  market_hash_name?: string
  image_url?: string
  template_id: number
  current_price: number
  steam_price: number | null
  lowest_price: number | null
  discount_rate: number | null
  sell_count: number
  buy_count: number
  supply_demand_ratio: number | null
  change_7d: number | null
  change_30d: number | null
  volatility: number | null
  risk_level: string
  suggestion: string
  liquidity_score: number
  volume_24h?: number | null
  avg_price_7d: number | null
  avg_price_30d: number | null
  trend_data: TrendPoint[]
  platform_prices: PlatformPrice[]
  history_sync?: HistorySync | null
  ai_report?: AiReport
  v5?: boolean
}

export interface User {
  id: number
  username: string
}

export interface HistoryItem {
  keyword: string
  market_hash_name?: string | null
  image_url?: string
  created_at?: string
}

export interface Favorite {
  template_id: number
  name: string
  current_price: number
  steam_price: number
  market_hash_name?: string | null
  image_url?: string
  added_at?: string
}

export interface FavoriteInput {
  template_id: number
  name: string
  current_price: number
  steam_price: number
  market_hash_name?: string
}
