Component({
  properties: {
    points: { type: Array, value: [] },
  },
  observers: {
    points() { this.draw() },
  },
  lifetimes: {
    ready() { this.draw() },
  },
  methods: {
    draw() {
      const points = (this.properties.points || []) as Array<{ price: number | string }>
      if (points.length < 2) return
      this.createSelectorQuery().select('#chart').fields({ node: true, size: true }).exec((result) => {
        const info = result[0]
        if (!info?.node || !info.width) return
        const canvas = info.node as WechatMiniprogram.Canvas
        const context = canvas.getContext('2d')
        const ratio = wx.getSystemInfoSync().pixelRatio
        canvas.width = info.width * ratio
        canvas.height = info.height * ratio
        context.scale(ratio, ratio)
        const values = points.map((point) => Number(point.price)).filter(Number.isFinite)
        if (values.length < 2) return
        const min = Math.min(...values)
        const max = Math.max(...values)
        const range = max - min || 1
        const width = info.width
        const height = info.height
        context.clearRect(0, 0, width, height)
        context.strokeStyle = '#55e6a5'
        context.lineWidth = 2
        context.beginPath()
        values.forEach((value, index) => {
          const x = 8 + index / (values.length - 1) * (width - 16)
          const y = height - 12 - (value - min) / range * (height - 24)
          if (index === 0) context.moveTo(x, y)
          else context.lineTo(x, y)
        })
        context.stroke()
      })
    },
  },
})
