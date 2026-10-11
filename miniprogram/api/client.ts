import { getApiBaseUrl } from '../config/env'
import type { Analysis, HistorySyncStatus, OpportunityCategory, OpportunityList, Suggestion } from './types'

interface Envelope<T> { success: boolean; data?: T; error?: string }

export class ApiError extends Error {
  constructor(message: string, readonly statusCode = 0) { super(message) }
}

function query(values: Record<string, string | number | undefined>): string {
  return Object.entries(values)
    .filter(([, value]) => value !== undefined && value !== '')
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`)
    .join('&')
}

function request<T>(path: string): Promise<T> {
  return new Promise((resolve, reject) => {
    wx.request<Envelope<T>>({
      url: `${getApiBaseUrl()}${path}`,
      method: 'GET',
      timeout: 12000,
      success(response) {
        const payload = response.data
        if (response.statusCode < 200 || response.statusCode >= 300 || !payload?.success) {
          reject(new ApiError(payload?.error || `请求失败（${response.statusCode}）`, response.statusCode))
          return
        }
        resolve(payload.data as T)
      },
      fail(error) {
        const detail = error.errMsg || ''
        console.warn('行情请求失败', detail)
        const message = /timeout/i.test(detail)
          ? '请求超时，请稍后重试'
          : /domain|域名/i.test(detail)
            ? '请求域名未配置，请检查小程序后台的 request 合法域名'
            : /ssl|cert|handshake/i.test(detail)
              ? 'HTTPS 证书校验失败'
              : '无法连接行情服务'
        reject(new ApiError(message))
      },
    })
  })
}

export const api = {
  suggest(keyword: string) {
    return request<Suggestion[]>(`/api/mp/v1/suggest?${query({ keyword })}`)
  },
  analyze(keyword: string, marketHashName = '', templateId = 0) {
    return request<Analysis>(`/api/mp/v1/analyze?${query({
      keyword,
      market_hash_name: marketHashName,
      template_id: templateId > 0 ? templateId : undefined,
    })}`)
  },
  historySync(marketHashName: string) {
    return request<HistorySyncStatus>(`/api/mp/v1/history-sync?${query({ market_hash_name: marketHashName })}`)
  },
  opportunities(options: {
    category: OpportunityCategory
    page: number
    pageSize?: number
    minConfidence?: number
  }) {
    return request<OpportunityList>(`/api/mp/v1/opportunities?${query({
      category: options.category,
      page: options.page,
      page_size: options.pageSize || 12,
      min_confidence: options.minConfidence,
    })}`)
  },
}

export function assetUrl(path?: string): string {
  if (!path) return ''
  if (/^https?:\/\//.test(path)) return path
  return `${getApiBaseUrl()}${path.startsWith('/') ? path : `/${path}`}`
}
