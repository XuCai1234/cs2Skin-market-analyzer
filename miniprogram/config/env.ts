const DEFAULT_API_BASE_URL = 'http://127.0.0.1:5080'

export function getApiBaseUrl(): string {
  const overridden = wx.getStorageSync<string>('apiBaseUrl')
  return (overridden || DEFAULT_API_BASE_URL).replace(/\/$/, '')
}
