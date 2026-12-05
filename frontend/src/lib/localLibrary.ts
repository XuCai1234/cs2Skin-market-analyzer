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

/** 历史记录按「饰品」聚合：名称去掉磨损后缀，同一饰品的不同磨损只保留最近一条。 */
const WEAR_SUFFIX = /^(.*?) \((崭新出厂|略有磨损|久经沙场|破损不堪|战痕累累|Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$/

export function baseItemName(name: string): string {
  const value = (name || '').trim()
  return value.match(WEAR_SUFFIX)?.[1]?.trim() || value
}

export function loadLocalHistory(): HistoryItem[] {
  const seen = new Set<string>()
  const items: HistoryItem[] = []
  for (const item of readList<HistoryItem>(HISTORY_KEY)) {
    const displayName = baseItemName(item.display_name || item.keyword || '')
    if (!displayName || seen.has(displayName)) continue
    seen.add(displayName)
    items.push({ ...item, display_name: displayName })
  }
  return items
}

export function addLocalHistory(entry: HistoryItem): void {
  const keyword = (entry.keyword || '').trim()
  if (!keyword) return
  const displayName = baseItemName(entry.display_name || keyword) || keyword
  const items = loadLocalHistory().filter((item) => (item.display_name || baseItemName(item.keyword)) !== displayName)
  items.unshift({ ...entry, display_name: displayName, keyword, created_at: entry.created_at || newStamp() })
  writeList(HISTORY_KEY, items.slice(0, HISTORY_LIMIT))
}

export function clearLocalHistory(): void {
  writeList(HISTORY_KEY, [])
}
