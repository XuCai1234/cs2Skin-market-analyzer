import type { Favorite, HistoryItem } from '@/api/types'

/** 账号模块关闭时，收藏与搜索历史保存在当前浏览器（localStorage）。 */
const FAVORITES_KEY = 'cs2.local.favorites.v1'
const HISTORY_KEY = 'cs2.local.history.v1'
const FAVORITES_LIMIT = 200
const HISTORY_LIMIT = 50

function readList<T>(key: string): T[] {
  if (typeof window === 'undefined') return []
  try {
    const raw = window.localStorage.getItem(key)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    return Array.isArray(parsed) ? (parsed as T[]) : []
  } catch {
    return []
  }
}

function writeList<T>(key: string, items: T[]): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(key, JSON.stringify(items))
  } catch {
    // 隐私模式或存储配额不足时静默降级，不影响行情功能。
  }
}

function newStamp(): string {
  return new Date().toLocaleString('zh-CN', { hour12: false })
}

function sameFavorite(favorite: Favorite, marketHashName: string, templateId: number): boolean {
  if (marketHashName && favorite.market_hash_name === marketHashName) return true
  return templateId > 0 && favorite.template_id === templateId
}

export function loadLocalFavorites(): Favorite[] {
  return readList<Favorite>(FAVORITES_KEY)
}

export function isLocalFavorited(marketHashName: string, templateId: number): boolean {
  return loadLocalFavorites().some((favorite) => sameFavorite(favorite, marketHashName, templateId))
}

/** 切换收藏，返回切换后的状态。 */
export function toggleLocalFavorite(input: Favorite): boolean {
  const items = loadLocalFavorites()
  const index = items.findIndex((favorite) =>
    sameFavorite(favorite, input.market_hash_name || '', input.template_id),
  )
  if (index >= 0) {
    items.splice(index, 1)
    writeList(FAVORITES_KEY, items)
    return false
  }
  items.unshift({ ...input, added_at: input.added_at || newStamp() })
  writeList(FAVORITES_KEY, items.slice(0, FAVORITES_LIMIT))
  return true
}

export function loadLocalHistory(): HistoryItem[] {
  return readList<HistoryItem>(HISTORY_KEY)
}

export function addLocalHistory(entry: HistoryItem): void {
  const keyword = (entry.keyword || '').trim()
  if (!keyword) return
  const items = loadLocalHistory().filter((item) => item.keyword !== keyword)
  items.unshift({ ...entry, keyword, created_at: entry.created_at || newStamp() })
  writeList(HISTORY_KEY, items.slice(0, HISTORY_LIMIT))
}

export function clearLocalHistory(): void {
  writeList(HISTORY_KEY, [])
}
