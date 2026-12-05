export interface ApiEnvelope<T> {
  success: boolean
  data: T
  error?: string
  error_code?: string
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

export interface RandomItem {
  id: string
  name: string
  base_name: string
  market_hash_name: string
  image_url: string
  weapon: string
  wear: string
  popular: boolean
  lowest_price: number | null
}

export interface PlatformPrice {
  platform: string
  sell_price: number
  sell_count: number
  bidding_price: number
  bidding_count: number
  platform_item_id?: string
  update_time?: number | null
  data_age_seconds?: number | null
  timestamp_valid?: boolean | null
  is_stale?: boolean
  ask_valid?: boolean
  bid_valid?: boolean
  validation_flags?: string[]
}

export interface TrendPoint {
  localDate: string
  price: number | string
  price_value?: number
  listing_count?: number | string | null
  source?: string
}

export interface HistorySync {
  status: 'queued' | 'running' | 'completed' | 'failed'
  inserted_points?: number
  expected_points?: number | null
  available_days?: number
  error?: string | null
  /** sync = 网站同步历史（价格 + 全平台在售数量）；kline = 退化成单平台价格 K 线 */
  source?: 'sync' | 'kline' | 'unknown'
  /** 数据是否已过期；过期 ≠ 退化，旧数据不是坏数据 */
  stale?: boolean
  /** 同步口径最后一次真正落盘的时间 */
  last_synced_at?: string | null
  /** 退化时的简短原因，仅用于悬浮提示 */
  degraded_reason?: string | null
  /** 本机快照（steamdt:<平台>，值已是全平台合计）最新一次在售数量的时间 */
  snapshot_listing_at?: string | null
}

export interface AiReport {
  status: 'ok' | 'not_requested' | 'unavailable' | 'failed' | 'error' | 'quota_exceeded'
  content?: string | null
  provider?: string
  error?: string | null
  quota?: AiQuota
  cached?: boolean
  using_personal_key?: boolean
}

export interface AiQuota {
  daily_limit: number
  used: number
  remaining: number
  reset_at: string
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
  transaction_count_24h?: number | null
  transaction_amount_24h?: number | null
  transaction_observed_hours?: number
  transaction_as_of?: string | null
  liquidity?: {
    scope: string
    platforms: Array<Record<string, string | number | null>>
    slippage: null
    slippage_reason: string
  } | null
  avg_price_7d: number | null
  avg_price_30d: number | null
  trend_data: TrendPoint[]
  platform_prices: PlatformPrice[]
  history_sync?: HistorySync | null
  ai_report?: AiReport
  ai_context_id?: string
  /** 原磨损无报价、已回退到其他磨损时返回 */
  wear_fallback?: { from: string; to: string } | null
  v5?: boolean
}

export interface User {
  id: number
  username: string
  is_admin?: boolean
  must_change_password?: boolean
}

export interface HistoryItem {
  keyword: string
  display_name?: string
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

export interface FavoriteIdentity {
  template_id: number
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
  price_percentile_365d: number | null
  median_deviation_365d: number | null
  change_90d: number | null
  change_180d: number | null
  change_365d: number | null
  max_drawdown_365d: number | null
  volatility_365d: number | null
  listing_change_90d: number | null
  listing_count: number
  bid_count: number
  coverage_days: number
  sample_count: number
  latest_at: string | null
  updated_at: string
  risk_tags: string[]
  reasons: string[]
  components: { valuation: number; supply: number; liquidity: number; stability: number }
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

export type ValveImpact = 'high' | 'medium' | 'low' | 'none'

export type ValveSource = 'steam_news' | 'cs_blog' | 'reddit'

export interface ValveUpdate {
  id: number
  source: ValveSource
  title: string
  url: string
  summary: string
  ai_analysis: string | null
  impact_level: ValveImpact | null
  score: number | null
  tags: string[]
  published_at: string | null
  fetched_at: string | null
}

export interface ValveUpdateList {
  items: ValveUpdate[]
  limit: number
  offset: number
  count: number
}

/** V社动向采集健康度（来自采集器心跳，时间为 UTC 字符串）。 */
export interface ValveHealth {
  status: 'ok' | 'stale' | 'unknown'
  last_checked_at: string | null
  last_success_at: string | null
  last_error: string | null
  latest_update_at: string | null
  fetched: number
  inserted: number
  analyzed: number
  pending_notify: number
  email_configured: boolean
  interval_minutes: number
}
