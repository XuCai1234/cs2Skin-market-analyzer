import { api, assetUrl } from '../../api/client'
import type { Suggestion, WearOption } from '../../api/types'
import { money } from '../../utils/format'

interface SuggestionView extends Suggestion {
  display_image: string
  display_price: string
}

Page({
  data: {
    query: '',
    suggestions: [] as SuggestionView[],
    loading: false,
    error: '',
    examples: ['AK-47 | 红线', 'AWP | 二西莫夫', 'M4A1-S | 印花集'],
  },

  _timer: undefined as ReturnType<typeof setTimeout> | undefined,

  onUnload() {
    if (this._timer) clearTimeout(this._timer)
  },

  onInput(event: WechatMiniprogram.Input) {
    const query = event.detail.value.trim()
    this.setData({ query, error: '' })
    if (this._timer) clearTimeout(this._timer)
    if (!query) {
      this.setData({ suggestions: [], loading: false })
      return
    }
    this._timer = setTimeout(() => this.search(query), 280)
  },

  onSubmit() {
    const query = this.data.query.trim()
    if (query) this.search(query)
  },

  onExample(event: WechatMiniprogram.TouchEvent) {
    const query = String(event.currentTarget.dataset.value || '')
    this.setData({ query })
    this.search(query)
  },

  async search(query: string) {
    this.setData({ loading: true, error: '' })
    try {
      const suggestions = await api.suggest(query)
      if (this.data.query !== query) return
      this.setData({
        suggestions: suggestions.map((item) => ({
          ...item,
          display_image: assetUrl(item.image_url),
          display_price: item.price > 0 ? money(item.price) : '待查询',
        })),
        error: suggestions.length ? '' : '未找到匹配饰品',
      })
    } catch (error) {
      if (this.data.query === query) {
        this.setData({ error: error instanceof Error ? error.message : '搜索失败' })
      }
    } finally {
      if (this.data.query === query) this.setData({ loading: false })
    }
  },

  openSuggestion(event: WechatMiniprogram.TouchEvent) {
    const index = Number(event.currentTarget.dataset.index)
    const item = this.data.suggestions[index]
    if (!item) return
    const wear = item.wear_options[0]
    this.openDetail(item.name, wear || {
      id: item.id,
      name: '默认',
      hash_name: item.hash_name,
    })
  },

  openWear(event: WechatMiniprogram.TouchEvent) {
    const itemIndex = Number(event.currentTarget.dataset.item)
    const wearIndex = Number(event.currentTarget.dataset.wear)
    const item = this.data.suggestions[itemIndex]
    const wear = item?.wear_options[wearIndex]
    if (item && wear) this.openDetail(item.name, wear)
  },

  openDetail(name: string, wear: WearOption) {
    wx.navigateTo({
      url: `/pages/detail/index?name=${encodeURIComponent(name)}&hash=${encodeURIComponent(wear.hash_name)}&templateId=${wear.id}`,
    })
  },
})
