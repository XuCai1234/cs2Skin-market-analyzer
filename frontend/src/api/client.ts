import type {
  Analysis,
  ApiEnvelope,
  Favorite,
  FavoriteIdentity,
  FavoriteInput,
  HistoryItem,
  HistorySync,
  OpportunityCategory,
  OpportunityList,
  RandomItem,
  Suggestion,
  User,
  ValveHealth,
  ValveImpact,
  ValveSource,
  ValveUpdate,
  ValveUpdateList,
} from './types'
import type { AiLength, AiPerspective } from '@/preferences'
import { API_BASE } from '@/lib/env'

interface AnalyzeOptions {
  signal?: AbortSignal
  templateId?: number
}

export class ApiError extends Error {
  readonly status: number
  readonly code?: string
  readonly data?: unknown

  constructor(message: string, status: number, code?: string, data?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.data = data
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: API_BASE ? 'include' : 'same-origin',
    ...init,
    headers: {
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  })
  let payload: ApiEnvelope<T>
  try {
    payload = (await response.json()) as ApiEnvelope<T>
  } catch {
    throw new ApiError(
      response.ok ? '服务器返回了无法识别的响应' : `请求失败（HTTP ${response.status}）`,
      response.status,
    )
  }
  if (!payload || typeof payload !== 'object' || typeof payload.success !== 'boolean') {
    throw new ApiError('服务器返回的数据格式不正确', response.status)
  }
  if (!response.ok || !payload.success) {
    throw new ApiError(payload.error || '请求失败', response.status, payload.error_code, payload.data)
  }
  if (!('data' in payload)) {
    return undefined as T
  }
  return payload.data
}

function query(params: Record<string, string | number | boolean | undefined>) {
  const values = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== '') values.set(key, String(value))
  })
  return values.toString()
}

export const api = {
  async suggest(keyword: string, signal?: AbortSignal) {
    const result = await request<Suggestion[]>(`/api/suggest?${query({ keyword })}`, { signal })
    if (!Array.isArray(result)) return []
    return result
      .filter((item) =>
        item && typeof item.name === 'string' && typeof item.hash_name === 'string')
      .map((item) => ({
        ...item,
        wear_options: Array.isArray(item.wear_options) ? item.wear_options : [],
      }))
  },
  async randomItems(count: number, exclude: string[] = [], signal?: AbortSignal) {
    const result = await request<RandomItem[]>(`/api/random-items?${query({ count, exclude: exclude.join(',') })}`, { signal })
    if (!Array.isArray(result)) return []
    return result.filter((item) => item && typeof item.name === 'string' && typeof item.market_hash_name === 'string')
  },
  async analyze(
    keyword: string,
    marketHashName?: string,
    options: AnalyzeOptions = {},
  ) {
    const { signal, templateId } = options
    const result = await request<Analysis>(
      `/api/analyze?${query({
        keyword,
        market_hash_name: marketHashName,
        template_id: templateId && templateId > 0 ? templateId : undefined,
      })}`,
      { signal },
    )
    if (!result || typeof result !== 'object') {
      throw new ApiError('服务器返回的分析数据格式不正确', 200)
    }
    return {
      ...result,
      trend_data: Array.isArray(result.trend_data)
        ? result.trend_data.filter((point) =>
            point && typeof point.localDate === 'string' && point.localDate.length >= 10)
        : [],
      platform_prices: Array.isArray(result.platform_prices) ? result.platform_prices : [],
    }
  },
  historySync(marketHashName: string) {
    return request<HistorySync>(
      `/api/history-sync?${query({ market_hash_name: marketHashName })}`,
    )
  },
  retryHistorySync(marketHashName: string) {
    return request<HistorySync>('/api/history-sync/retry', {
      method: 'POST',
      body: JSON.stringify({ market_hash_name: marketHashName }),
    })
  },
  aiAnalysis(options: {
    contextId: string
    length: AiLength
    perspective: AiPerspective
    personalKey?: string
  }) {
    return request<import('./types').AiReport>('/api/ai-analysis', {
      method: 'POST',
      headers: options.personalKey
        ? { 'X-DeepSeek-Api-Key': options.personalKey }
        : undefined,
      body: JSON.stringify({
        context_id: options.contextId,
        length: options.length,
        perspective: options.perspective,
      }),
    })
  },
  me: () => request<User | null>('/api/auth/me'),
  captchaUrl(nonce: number) {
    return `/api/auth/captcha?nonce=${nonce}`
  },
  authenticate(mode: 'login' | 'register', username: string, password: string, captcha = '') {
    return request<User>(`/api/auth/${mode}`, {
      method: 'POST',
      body: JSON.stringify({ username, password, captcha }),
    })
  },
  logout: () => request<undefined>('/api/auth/logout', { method: 'POST' }),
  changePassword(currentPassword: string, newPassword: string) {
    return request<undefined>('/api/auth/password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    })
  },
  async history() {
    const result = await request<HistoryItem[]>('/api/history')
    return Array.isArray(result) ? result : []
  },
  clearHistory: () => request<{ deleted: number }>('/api/history', { method: 'DELETE' }),
  async favorites() {
    const result = await request<Favorite[]>('/api/favorites')
    return Array.isArray(result) ? result : []
  },
  favoriteStatus: (templateId: number) =>
    request<boolean>(`/api/favorites/check/${templateId}`),
  addFavorite(input: FavoriteInput) {
    return request<FavoriteIdentity>('/api/favorites', {
      method: 'POST',
      body: JSON.stringify(input),
    })
  },
  removeFavorite: (templateId: number) =>
    request<undefined>(`/api/favorites/${templateId}`, { method: 'DELETE' }),
  opportunities(options: {
    category?: OpportunityCategory
    priceMin?: number
    priceMax?: number
    minScore?: number
    minConfidence?: number
    sort?: 'score' | 'confidence' | 'price_asc' | 'price_desc' | 'updated'
    page?: number
    pageSize?: number
  } = {}, signal?: AbortSignal) {
    return request<OpportunityList>(`/api/opportunities?${query({
      category: options.category,
      price_min: options.priceMin,
      price_max: options.priceMax,
      min_score: options.minScore,
      min_confidence: options.minConfidence,
      sort: options.sort,
      page: options.page,
      page_size: options.pageSize,
    })}`, { signal })
  },
  valveUpdates(options: {
    limit?: number
    offset?: number
    source?: ValveSource
    impactLevel?: ValveImpact
  } = {}, signal?: AbortSignal) {
    return request<ValveUpdateList>(`/api/valve-updates?${query({
      limit: options.limit,
      offset: options.offset,
      source: options.source,
      impact_level: options.impactLevel,
    })}`, { signal })
  },
  valveHealth() {
    return request<ValveHealth>('/api/valve-updates/health')
  },
  valveLatest() {
    return request<ValveUpdate | null>('/api/valve-updates/latest')
  },
}
