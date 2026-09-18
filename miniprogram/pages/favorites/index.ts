import { assetUrl } from '../../api/client'
import type { FavoriteItem } from '../../api/types'
import { listFavorites, removeFavorite } from '../../utils/favorites'
import { money } from '../../utils/format'

interface FavoriteView extends FavoriteItem {
  display_image: string
  display_price: string
  display_date: string
}

Page({
  data: { favorites: [] as FavoriteView[] },

  onShow() { this.refresh() },

  refresh() {
    this.setData({
      favorites: listFavorites().map((item) => ({
        ...item,
        display_image: assetUrl(item.image_url),
        display_price: money(item.current_price),
        display_date: formatDate(item.saved_at),
      })),
    })
  },

  openDetail(event: WechatMiniprogram.TouchEvent) {
    const index = Number(event.currentTarget.dataset.index)
    const item = this.data.favorites[index]
    if (!item) return
    wx.navigateTo({
      url: `/pages/detail/index?name=${encodeURIComponent(item.name)}&hash=${encodeURIComponent(item.market_hash_name)}&templateId=${item.template_id}`,
    })
  },

  remove(event: WechatMiniprogram.TouchEvent) {
    const index = Number(event.currentTarget.dataset.index)
    const item = this.data.favorites[index]
    if (!item) return
    wx.showModal({
      title: '取消收藏',
      content: `确定移除“${item.name}”吗？`,
      success: (result) => {
        if (!result.confirm) return
        removeFavorite(item.market_hash_name)
        this.refresh()
      },
    })
  },

  goSearch() { wx.switchTab({ url: '/pages/search/index' }) },
})

function formatDate(timestamp: number): string {
  const value = new Date(timestamp)
  return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`
}
