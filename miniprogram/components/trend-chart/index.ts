Component({
  properties: {
    points: { type: Array, value: [] },
    metric: { type: String, value: 'price' },
    sampleCount: { type: Number, value: 0 },
  },
  observers: {
    'points, metric, sampleCount'() { wx.nextTick(() => this.draw()) },
  },
  lifetimes: {
    ready() { this.draw() },
  },
  methods: {
    draw() {
      const points = (this.properties.points || []) as Array<{
        price: number | string
        listing_count?: number | null
        localDate: string
      }>
      const listing = this.properties.metric === 'listing'
      const valid = points
        .map((point, index) => ({
          value: listing ? (point.listing_count == null ? NaN : Number(point.listing_count)) : Number(point.price),
          index,
        }))
        .filter((point) => Number.isFinite(point.value) && (listing ? point.value >= 0 : point.value > 0))
      if (valid.length < 2) return
      this.createSelectorQuery().select('#chart').fields({ node: true, size: true }).exec((result) => {
        const info = result[0]
        if (!info?.node || !info.width || !info.height) return
        const canvas = info.node as WechatMiniprogram.Canvas
        const context = canvas.getContext('2d')
        const ratio = wx.getSystemInfoSync().pixelRatio
        canvas.width = Math.round(info.width * ratio)
        canvas.height = Math.round(info.height * ratio)
        context.scale(ratio, ratio)
        const width = info.width
        const height = info.height
        const left = 58
        const right = 12
        const top = 14
        const bottom = 28
        const plotWidth = width - left - right
        const plotHeight = height - top - bottom
        if (plotWidth <= 0 || plotHeight <= 0) return
        const values = valid.map((point) => point.value)
        const min = Math.min(...values)
        const max = Math.max(...values)
        const padding = min === max ? Math.max(max * 0.02, 1) : 0
        const low = min - padding
        const high = max + padding
        const range = high - low
        context.clearRect(0, 0, width, height)
        context.font = '10px sans-serif'
        context.lineWidth = 1
        context.textBaseline = 'middle'
        for (let tick = 0; tick <= 2; tick++) {
          const y = top + plotHeight * tick / 2
          const value = high - range * tick / 2
          context.strokeStyle = '#263342'
          context.beginPath()
          context.moveTo(left, y)
          context.lineTo(width - right, y)
          context.stroke()
          context.fillStyle = '#8793a3'
          context.textAlign = 'right'
          context.fillText(listing ? countLabel(value) : priceLabel(value), left - 6, y)
        }
        context.textBaseline = 'top'
        for (let tick = 0; tick <= 3; tick++) {
          const fraction = tick / 3
          const index = Math.round(fraction * (points.length - 1))
          const x = left + plotWidth * fraction
          context.fillStyle = '#8793a3'
          context.textAlign = tick === 0 ? 'left' : tick === 3 ? 'right' : 'center'
          context.fillText(String(points[index].localDate || '').slice(5, 10), x, top + plotHeight + 7)
        }
        context.strokeStyle = listing ? '#f9c66d' : '#55e6a5'
        context.lineWidth = 1.8
        context.beginPath()
        valid.forEach((point, index) => {
          const x = left + point.index / (points.length - 1) * plotWidth
          const y = top + (high - point.value) / range * plotHeight
          if (index === 0) context.moveTo(x, y)
          else context.lineTo(x, y)
        })
        context.stroke()
      })
    },
  },
})

function priceLabel(value: number): string {
  const decimals = value < 10 ? 2 : value < 1000 ? 1 : 0
  return `¥${value.toFixed(decimals).replace(/\B(?=(\d{3})+(?!\d))/g, ',')}`
}

function countLabel(value: number): string {
  return Math.round(value).toLocaleString('en-US')
}
