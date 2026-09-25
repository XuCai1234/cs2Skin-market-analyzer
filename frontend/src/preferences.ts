export type TrendRange = 30 | 90 | 180 | 365
export type AiLength = 'concise' | 'detailed'
export type AiPerspective = 'balanced' | 'buyer' | 'seller'

export interface UserPreferences {
  aiLength: AiLength
  aiPerspective: AiPerspective
  trendRange: TrendRange
  showListingCount: boolean
}

export const PREFERENCES_STORAGE_KEY = 'youpin.preferences.v1'

export const DEFAULT_PREFERENCES: UserPreferences = {
  aiLength: 'detailed',
  aiPerspective: 'balanced',
  trendRange: 30,
  showListingCount: true,
}

const TREND_RANGES: TrendRange[] = [30, 90, 180, 365]
const AI_LENGTHS: AiLength[] = ['concise', 'detailed']
const AI_PERSPECTIVES: AiPerspective[] = ['balanced', 'buyer', 'seller']

export function loadPreferences(): UserPreferences {
  try {
    const raw = window.localStorage.getItem(PREFERENCES_STORAGE_KEY)
    if (!raw) return DEFAULT_PREFERENCES
    const value = JSON.parse(raw) as Partial<UserPreferences> | null
    if (!value || typeof value !== 'object') return DEFAULT_PREFERENCES
    return {
      aiLength: AI_LENGTHS.includes(value.aiLength as AiLength)
        ? value.aiLength as AiLength
        : DEFAULT_PREFERENCES.aiLength,
      aiPerspective: AI_PERSPECTIVES.includes(value.aiPerspective as AiPerspective)
        ? value.aiPerspective as AiPerspective
        : DEFAULT_PREFERENCES.aiPerspective,
      trendRange: TREND_RANGES.includes(value.trendRange as TrendRange)
        ? value.trendRange as TrendRange
        : DEFAULT_PREFERENCES.trendRange,
      showListingCount: typeof value.showListingCount === 'boolean'
        ? value.showListingCount
        : typeof (value as Partial<UserPreferences> & { showVolume?: boolean }).showVolume === 'boolean'
          ? (value as Partial<UserPreferences> & { showVolume: boolean }).showVolume
          : DEFAULT_PREFERENCES.showListingCount,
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
