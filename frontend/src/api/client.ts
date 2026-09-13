import type {
  Analysis,
  ApiEnvelope,
  Favorite,
  FavoriteInput,
  HistoryItem,
  HistorySync,
  Suggestion,
  User,
} from './types'

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: 'same-origin',
    ...init,
    headers: {
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  })
  const payload = (await response.json()) as ApiEnvelope<T>
  if (!response.ok || !payload.success) {
    throw new ApiError(payload.error || '请求失败', response.status)
  }
  return payload.data
}

function query(params: Record<string, string | boolean | undefined>) {
  const values = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== '') values.set(key, String(value))
  })
  return values.toString()
}

export const api = {
  suggest(keyword: string, signal?: AbortSignal) {
    return request<Suggestion[]>(`/api/suggest?${query({ keyword })}`, { signal })
  },
  analyze(keyword: string, marketHashName?: string, includeAi?: boolean) {
    return request<Analysis>(
      `/api/analyze?${query({
        keyword,
        market_hash_name: marketHashName,
        include_ai: includeAi || undefined,
      })}`,
    )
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
  me: () => request<User | null>('/api/auth/me'),
  authenticate(mode: 'login' | 'register', username: string, password: string) {
    return request<User>(`/api/auth/${mode}`, {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
  },
  logout: () => request<undefined>('/api/auth/logout', { method: 'POST' }),
  history: () => request<HistoryItem[]>('/api/history'),
  favorites: () => request<Favorite[]>('/api/favorites'),
  favoriteStatus: (templateId: number) =>
    request<boolean>(`/api/favorites/check/${templateId}`),
  addFavorite(input: FavoriteInput) {
    return request<undefined>('/api/favorites', {
      method: 'POST',
      body: JSON.stringify(input),
    })
  },
  removeFavorite: (templateId: number) =>
    request<undefined>(`/api/favorites/${templateId}`, { method: 'DELETE' }),
}
