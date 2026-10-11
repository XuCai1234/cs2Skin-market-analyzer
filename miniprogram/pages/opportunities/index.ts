import { api, assetUrl } from '../../api/client'
import type { Opportunity, OpportunityCategory } from '../../api/types'
import { addFavorite, isFavorite, removeFavorite } from '../../utils/favorites'
import { money, plainPercent } from '../../utils/format'

interface OpportunityView extends Opportunity {
  display_image: string
  display_price: string
  display_position: string
  display_change: string
  favorited: boolean
}

const TABS: Array<{ value: OpportunityCategory; label: string }> = [
  { value: 'overall', label: '综合' },
  { value: 'undervalued', label: '低估' },
  { value: 'supply', label: '供给' },
  { value: 'stable', label: '稳健' },
]

Page({
  _loadSeq: 0,
  data: {
    tabs: TABS,
    category: 'overall' as OpportunityCategory,
    items: [] as OpportunityView[],
    page: 1,
    totalPages: 1,
    total: 0,
    candidateCount: 0,
    validCount: 0,
    freshness: '未知',
    qualifiedOnly: false,
    loading: true,
    error: '',
  },

  onLoad() { this.load() },
  onShow() { this.refreshFavoriteState() },
  onPullDownRefresh() { this.load().finally(() => wx.stopPullDownRefresh()) },

  selectTab(event: WechatMiniprogram.TouchEvent) {
    const category = String(event.currentTarget.dataset.value) as OpportunityCategory
    this.setData({ category, page: 1 })
    this.load()
  },

  toggleQualified() {
    this.setData({ qualifiedOnly: !this.data.qualifiedOnly, page: 1 })
    this.load()
  },

  previousPage() {
    if (this.data.page <= 1) return
    this.setData({ page: this.data.page - 1 })
    this.load()
  },

  nextPage() {
    if (this.data.page >= this.data.totalPages) return
    this.setData({ page: this.data.page + 1 })
    this.load()
  },

  async load() {
    const requestId = ++this._loadSeq
    this.setData({ loading: true, error: '' })
    try {
      const result = await api.opportunities({
        category: this.data.category,
        page: this.data.page,
        pageSize: 12,
        minConfidence: this.data.qualifiedOnly ? 60 : 0,
      })
      if (requestId !== this._loadSeq) return
      this.setData({
        items: result.items.map(toView),
        total: result.total,
        totalPages: Math.max(1, Math.ceil(result.total / result.page_size)),
        candidateCount: result.candidate_count,
        validCount: result.valid_count,
        freshness: freshnessText(result.freshness),
      })
    } catch (error) {
      if (requestId === this._loadSeq) {
        this.setData({ error: error instanceof Error ? error.message : '加载失败' })
      }
    } finally {
      if (requestId === this._loadSeq) this.setData({ loading: false })
    }
  },

  refreshFavoriteState() {
    if (!this.data.items.length) return
    this.setData({ items: this.data.items.map((item) => ({ ...item, favorited: isFavorite(item.market_hash_name) })) })
  },

  openDetail(event: WechatMiniprogram.TouchEvent) {
    const index = Number(event.currentTarget.dataset.index)
    const item = this.data.items[index]
    if (!item) return
    wx.navigateTo({
      url: `/pages/detail/index?name=${encodeURIComponent(item.name)}&hash=${encodeURIComponent(item.market_hash_name)}&templateId=${item.template_id}`,
    })
  },

  toggleFavorite(event: WechatMiniprogram.TouchEvent) {
    const index = Number(event.currentTarget.dataset.index)
    const item = this.data.items[index]
    if (!item) return
    if (item.favorited) removeFavorite(item.market_hash_name)
    else addFavorite({
      name: item.name,
      market_hash_name: item.market_hash_name,
      template_id: item.template_id,
      image_url: item.image_url,
      current_price: item.current_price,
    })
    this.setData({ [`items[${index}].favorited`]: !item.favorited })
  },
})

function toView(item: Opportunity): OpportunityView {
  return {
    ...item,
    display_image: assetUrl(item.image_url),
    display_price: money(item.current_price),
    display_position: plainPercent(item.price_percentile_365d),
    display_change: item.change_365d == null ? '—' : `${item.change_365d > 0 ? '+' : ''}${item.change_365d.toFixed(1)}%`,
    favorited: isFavorite(item.market_hash_name),
  }
}

function freshnessText(value: string): string {
  return value === 'fresh' ? '最新' : value === 'stale' ? '待刷新' : value === 'empty' ? '无缓存' : '未知'
}
