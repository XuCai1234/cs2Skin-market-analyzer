const PRODUCTION_API_BASE_URL = 'https://cs2ins.site'

export function getApiBaseUrl(): string {
  const inDeveloperTools = wx.getSystemInfoSync().platform === 'devtools'
  if (inDeveloperTools && wx.getAccountInfoSync().miniProgram.envVersion === 'develop') {
    const overridden = wx.getStorageSync<string>('apiBaseUrl')
    if (overridden) return overridden.replace(/\/$/, '')
  }
  return PRODUCTION_API_BASE_URL
}
