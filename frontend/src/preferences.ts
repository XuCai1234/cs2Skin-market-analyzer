export type TrendRange = 30 | 90 | 180 | 365

export interface UserPreferences {
  autoAi: boolean
  trendRange: TrendRange
  showVolume: boolean
}

export const PREFERENCES_STORAGE_KEY = 'youpin.preferences.v1'

export const DEFAULT_PREFERENCES: UserPreferences = {
  autoAi: false,
  trendRange: 30,
  showVolume: true,
}

const TREND_RANGES: TrendRange[] = [30, 90, 180, 365]

export function loadPreferences(): UserPreferences {
  try {
    const raw = window.localStorage.getItem(PREFERENCES_STORAGE_KEY)
    if (!raw) return DEFAULT_PREFERENCES
    const value = JSON.parse(raw) as Partial<UserPreferences> | null
    if (!value || typeof value !== 'object') return DEFAULT_PREFERENCES
    return {
      autoAi: typeof value.autoAi === 'boolean' ? value.autoAi : DEFAULT_PREFERENCES.autoAi,
      trendRange: TREND_RANGES.includes(value.trendRange as TrendRange)
        ? value.trendRange as TrendRange
        : DEFAULT_PREFERENCES.trendRange,
      showVolume: typeof value.showVolume === 'boolean'
        ? value.showVolume
        : DEFAULT_PREFERENCES.showVolume,
    }
  } catch {
    return DEFAULT_PREFERENCES
  }
}

export function savePreferences(preferences: UserPreferences) {
  try {
    window.localStorage.setItem(PREFERENCES_STORAGE_KEY, JSON.stringify(preferences))
  } catch {
    // Storage can be unavailable in private browsing; keep the in-memory preference.
  }
}
