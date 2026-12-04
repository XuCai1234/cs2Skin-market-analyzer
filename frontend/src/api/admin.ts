import { request } from './client'
import type { User } from './types'

export interface AdminUser extends User {
  created_at: string
  last_login_at: string | null
  status: 'active' | 'suspended'
  suspension_reason: string | null
  suspended_at: string | null
  search_count: number
  fav_count: number
  ai_count: number
}

export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export interface AdminOverview {
  totals: {
    users: number
    suspended_users: number
    searches: number
    favorites: number
    ai_today: number
    failed_jobs: number
  }
  trend: Array<{ day: string; registrations: number; searches: number }>
}

export interface AdminHealth {
  database: { status: string; size_bytes: number }
  collectors: Array<{
    service_name: string
    status: string
    effective_status: 'ok' | 'running' | 'degraded' | 'stopped' | 'disabled' | 'stale'
    last_seen_at: string
    last_success_at: string | null
    last_error: string | null
    freshness: 'fresh' | 'stale'
    age_seconds: number
    metadata: Record<string, string | number>
  }>
  history_jobs: Record<string, number>
  /** 已完成任务的落盘口径分布：sync / kline / unknown */
  history_job_sources?: Record<string, number>
  /** 同步队列与熔断状态：熔断期间不会再去拉浏览器 */
  history_sync?: {
    open: boolean
    consecutive_failures: number
    opened_at: string | null
    queue_depth: number
    max_auto_attempts: number
  }
  latest_market_snapshot_at: string | null
  configuration: Record<string, boolean>
}

export interface AuditEntry {
  id: number
  admin_username: string
  action: string
  target_username: string | null
  details: Record<string, string>
  ip_address: string
  created_at: string
}

let csrfToken = ''

function query(values: Record<string, string | number | undefined>) {
  const params = new URLSearchParams()
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== '') params.set(key, String(value))
  })
  return params.toString()
}

function write<T>(path: string, method: string, body: object) {
  return request<T>(path, {
    method,
    headers: { 'X-CSRF-Token': csrfToken },
    body: JSON.stringify(body),
  })
}

export const adminApi = {
  async session() {
    const result = await request<{ user: User; csrf_token: string }>('/admin/api/session')
    csrfToken = result.csrf_token
    return result.user
  },
  overview: (days = 30) => request<AdminOverview>(`/admin/api/overview?days=${days}`),
  users: (page: number, q: string, status: string) =>
    request<Page<AdminUser>>(`/admin/api/users?${query({ page, page_size: 20, q, status })}`),
  setStatus: (id: number, status: 'active' | 'suspended', reason: string, password: string) =>
    write<{ id: number; status: string }>(`/admin/api/users/${id}/status`, 'PATCH', {
      status, reason, admin_password: password,
    }),
  resetPassword: (id: number, password: string) =>
    write<{ temporary_password: string }>(`/admin/api/users/${id}/reset-password`, 'POST', {
      admin_password: password,
    }),
  deleteUser: (id: number, username: string, password: string) =>
    write<undefined>(`/admin/api/users/${id}`, 'DELETE', {
      confirmation: username, admin_password: password,
    }),
  health: () => request<AdminHealth>('/admin/api/health'),
  valveRefresh: () => write<{ status: string }>('/admin/api/valve/refresh', 'POST', {}),
  audit: (page = 1) => request<Page<AuditEntry>>(`/admin/api/audit?page=${page}&page_size=20`),
}
