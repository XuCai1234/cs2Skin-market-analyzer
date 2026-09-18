import { api, assetUrl } from '../../api/client'
import type { Analysis } from '../../api/types'
import { addFavorite, isFavorite, removeFavorite } from '../../utils/favorites'
import { money, percent } from '../../utils/format'

interface AnalysisView extends Analysis {
  risk_class: 'risk-low' | 'risk-medium' | 'risk-high'
  display_image: string
  display_current_price: string
  display_steam_price: string
  display_discount: string
  display_change_7d: string
  display_change_30d: string
  display_volatility: string
  display_avg_7d: string
  display_avg_30d: string
}

Page({
  data: {
    keyword: '',
    marketHashName: '',
    templateId: 0,
    analysis: null as AnalysisView | null,
    loading: true,
    error: '',
    favorited: false,
  },

  onLoad(options: Record<string, string | undefined>) {
    const keyword = decode(options.name || '')
    const marketHashName = decode(options.hash || '')
    const templateId = Number(options.templateId || 0)
    this.setData({ keyword, marketHashName, templateId })
    this.loadAnalysis()
  },

  async loadAnalysis() {
    const { keyword, marketHashName, templateId } = this.data
    if (!keyword) {
      this.setData({ loading: false, error: '缺少饰品名称' })
      return
    }
    this.setData({ loading: true, error: '' })
    try {
      const value = await api.analyze(keyword, marketHashName, templateId)
      const analysis: AnalysisView = {
        ...value,
        risk_class: riskClass(value.risk_level),
        display_image: assetUrl(value.image_url),
        display_current_price: money(value.current_price),
        display_steam_price: money(value.steam_price),
        display_discount: percent(value.discount_rate == null ? null : -value.discount_rate),
        display_change_7d: percent(value.change_7d),
        display_change_30d: percent(value.change_30d),
        display_volatility: percent(value.volatility),
        display_avg_7d: money(value.avg_price_7d),
        display_avg_30d: money(value.avg_price_30d),
      }
      this.setData({
        analysis,
        favorited: isFavorite(value.market_hash_name),
        marketHashName: value.market_hash_name,
        templateId: value.template_id,
      })
      wx.setNavigationBarTitle({ title: value.name })
    } catch (error) {
      this.setData({ error: error instanceof Error ? error.message : '分析失败' })
    } finally {
      this.setData({ loading: false })
    }
  },

  toggleFavorite() {
    const analysis = this.data.analysis
    if (!analysis) return
    if (this.data.favorited) {
      removeFavorite(analysis.market_hash_name)
      this.setData({ favorited: false })
      wx.showToast({ title: '已取消收藏', icon: 'none' })
      return
    }
    addFavorite({
      name: analysis.name,
      market_hash_name: analysis.market_hash_name,
      template_id: analysis.template_id,
      image_url: analysis.image_url,
      current_price: analysis.current_price,
    })
    this.setData({ favorited: true })
    wx.showToast({ title: '已收藏', icon: 'success' })
  },
})

function decode(value: string): string {
  try { return decodeURIComponent(value) } catch { return value }
}

function riskClass(value: string): AnalysisView['risk_class'] {
  if (value === '低') return 'risk-low'
  if (value === '高') return 'risk-high'
  return 'risk-medium'
}
