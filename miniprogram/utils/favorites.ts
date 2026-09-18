import type { FavoriteItem } from '../api/types'

const STORAGE_KEY = 'cs2FavoritesV1'

export function listFavorites(): FavoriteItem[] {
  const value = wx.getStorageSync<FavoriteItem[]>(STORAGE_KEY)
  return Array.isArray(value) ? value : []
}

export function isFavorite(marketHashName: string): boolean {
  return listFavorites().some((item) => item.market_hash_name === marketHashName)
}

export function addFavorite(item: Omit<FavoriteItem, 'saved_at'>): FavoriteItem[] {
  const next = [
    { ...item, saved_at: Date.now() },
    ...listFavorites().filter((value) => value.market_hash_name !== item.market_hash_name),
  ]
  wx.setStorageSync(STORAGE_KEY, next)
  return next
}

export function removeFavorite(marketHashName: string): FavoriteItem[] {
  const next = listFavorites().filter((item) => item.market_hash_name !== marketHashName)
  wx.setStorageSync(STORAGE_KEY, next)
  return next
}
