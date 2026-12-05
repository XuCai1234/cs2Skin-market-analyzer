const rawBase = (import.meta.env.VITE_API_BASE ?? '').trim()

/** 安卓壳打包时指向线上 API；Web 构建留空 = 同源请求。 */
export const API_BASE = rawBase.replace(/\/+$/, '')

/** 仅 App 壳构建为 true；Web 构建恒为 false，保证移动端布局不会影响网页。 */
export const APP_SHELL = import.meta.env.VITE_APP_SHELL === '1'

/** 账号模块开关：暂时关闭（Web 端同样不显示登录/注册/收藏/历史）。
 *  后端 /api/auth/* 未改动，把这里改成 true 即可原样恢复。 */
export const AUTH_ENABLED = false
