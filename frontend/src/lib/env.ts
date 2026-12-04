const rawBase = (import.meta.env.VITE_API_BASE ?? '').trim()

/** 安卓壳打包时指向线上 API；Web 构建留空 = 同源请求。 */
export const API_BASE = rawBase.replace(/\/+$/, '')

/** 仅 App 壳构建为 true；Web 构建恒为 false，保证移动端布局不会影响网页。 */
export const APP_SHELL = import.meta.env.VITE_APP_SHELL === '1'
