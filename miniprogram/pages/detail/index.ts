import { api, assetUrl } from '../../api/client'
import type { Analysis, HistorySyncStatus, TrendPoint } from '../../api/types'
import { addFavorite, isFavorite, removeFavorite } from '../../utils/favorites'
import { money, percent } from '../../utils/format'
import { dailyTrend } from '../../utils/trend'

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
  display_as_of: string
  chart_trend_data: TrendPoint[]
  trend_price_count: number
  trend_listing_count: number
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
    trendMetric: 'price' as 'price' | 'listing',
    historyNotice: '',
  },

  _historyTimer: undefined as ReturnType<typeof setTimeout> | undefined,
  _historyPolls: 0,
  _active: true,

  onLoad(options: Record<string, string | undefined>) {
    this._active = true
    const keyword = decode(options.name || '')
    const marketHashName = decode(options.hash || '')
    const templateId = Number(options.templateId || 0)
    this.setData({ keyword, marketHashName, templateId })
    this.loadAnalysis()
  },

  onUnload() {
    this._active = false
    if (this._historyTimer) clearTimeout(this._historyTimer)
  },

  async loadAnalysis() {
    if (this._historyTimer) clearTimeout(this._historyTimer)
    this._historyPolls = 0
    const { keyword, marketHashName, templateId } = this.data
    if (!keyword) {
      this.setData({ loading: false, error: '缺少饰品名称' })
      return
    }
    this.setData({ loading: true, error: '' })
    try {
      const value = await api.analyze(keyword, marketHashName, templateId)
      if (!this._active) return
      const chartTrendData = dailyTrend(value.trend_data)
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
        display_as_of: value.as_of ? value.as_of.replace('T', ' ').slice(0, 16) : '',
        chart_trend_data: chartTrendData,
        trend_price_count: chartTrendData.filter((point) => Number.isFinite(Number(point.price)) && Number(point.price) > 0).length,
        trend_listing_count: chartTrendData.filter((point) =>
          point.listing_count != null && Number.isFinite(Number(point.listing_count)) && Number(point.listing_count) >= 0
        ).length,
      }
      this.setData({
        analysis,
        favorited: isFavorite(value.market_hash_name),
        marketHashName: value.market_hash_name,
        templateId: value.template_id,
      })
      wx.setNavigationBarTitle({ title: value.name })
      this.watchHistorySync(value.history_sync, value.market_hash_name)
    } catch (error) {
      this.setData({ error: error instanceof Error ? error.message : '分析失败' })
    } finally {
      this.setData({ loading: false })
    }
  },

  watchHistorySync(status: HistorySyncStatus | undefined, marketHashName: string) {
    this.setData({ historyNotice: historySyncNotice(status) })
    if (!status || (status.status !== 'queued' && status.status !== 'running')) return
    if (this._historyPolls >= 12) {
      this.setData({ historyNotice: '历史数据仍在后台补充，请稍后重新打开页面' })
      return
    }
    this._historyTimer = setTimeout(async () => {
      this._historyPolls += 1
      try {
        const latest = await api.historySync(marketHashName)
        if (!this._active || this.data.marketHashName !== marketHashName) return
        if (latest.status === 'completed') {
          this.loadAnalysis()
          return
        }
        this.watchHistorySync(latest, marketHashName)
      } catch {
        if (this._active) this.watchHistorySync(status, marketHashName)
      }
    }, 8000)
  },

  switchTrend(event: WechatMiniprogram.TouchEvent) {
    const metric = event.currentTarget.dataset.metric
    if (metric === 'price' || metric === 'listing') this.setData({ trendMetric: metric })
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

function historySyncNotice(status?: HistorySyncStatus): string {
  if (status?.status === 'queued') return '正在排队补充历史数据，完成后自动刷新'
  if (status?.status === 'running') return '正在补充历史数据，完成后自动刷新'
  if (status?.status === 'failed') return status.error || '历史补充失败，请稍后重试'
  return ''
}
