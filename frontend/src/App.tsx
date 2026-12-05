import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { api, ApiError } from './api/client'
import type {
  Analysis,
  Favorite,
  HistoryItem,
  Opportunity,
  Suggestion,
  User,
  WearOption,
} from './api/types'
import { AppShell } from '@/components/layout/AppShell'
import { AppProductPage } from '@/app/AppProductPage'
import { AppSearchPage } from '@/app/AppSearchPage'
import { SearchSection } from '@/components/search/SearchSection'
import { SearchBar } from '@/components/SearchBar'
import { Skeleton } from '@/components/ui/skeleton'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { TooltipProvider } from '@/components/ui/tooltip'
import { AlertCircle } from 'lucide-react'
import { formatError } from './utils/format'
import { loadPreferences, savePreferences, type UserPreferences } from './preferences'
import { HelpSheet, SettingsSheet } from '@/components/settings/UtilitySheets'
import { PasswordChangeDialog } from '@/components/auth/PasswordChangeDialog'
import { APP_SHELL, AUTH_ENABLED } from '@/lib/env'
import {
  addLocalHistory,
  clearLocalHistory,
  isLocalFavorited,
  loadLocalFavorites,
  loadLocalHistory,
  toggleLocalFavorite,
} from '@/lib/localLibrary'

const AnalysisResults = lazy(() => import('./components/AnalysisResults').then((module) => ({
  default: module.AnalysisResults,
})))
const AuthDialog = lazy(() => import('@/components/auth/AuthDialog').then((module) => ({
  default: module.AuthDialog,
})))
const ActivitySheet = lazy(() => import('@/components/history/ActivitySheet').then((module) => ({
  default: module.ActivitySheet,
})))
const OpportunityPage = lazy(() => import('@/components/opportunities/OpportunityPage').then((module) => ({
  default: module.OpportunityPage,
})))

const ValvePanel = lazy(() => import('@/components/valve/ValvePanel').then((module) => ({
  default: module.ValvePanel,
})))

interface AnalysisRequest {
  keyword: string
  marketHashName: string
  templateId: number
}

function App() {
  const [activeView, setActiveView] = useState<'search' | 'market' | 'opportunities' | 'valve'>(() => {
    if (window.location.hash === '#opportunities') return 'opportunities'
    if (window.location.hash === '#valve') return 'valve'
    return 'search'
  })
  const [query, setQuery] = useState('')
  const [wears, setWears] = useState<WearOption[]>([])
  const [selectedHash, setSelectedHash] = useState('')
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [analysisRequest, setAnalysisRequest] = useState<AnalysisRequest | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingStatus, setLoadingStatus] = useState('')
  const [error, setError] = useState('')
  const [user, setUser] = useState<User | null>(null)
  const [authMode, setAuthMode] = useState<'login' | 'register' | null>(null)
  const [panel, setPanel] = useState<'history' | 'favorites' | null>(null)
  const [utilityPanel, setUtilityPanel] = useState<'settings' | 'help' | null>(null)
  const [panelLoading, setPanelLoading] = useState(false)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [favorites, setFavorites] = useState<Favorite[]>([])
  const [favorited, setFavorited] = useState(false)
  const [favoriteBusy, setFavoriteBusy] = useState(false)
  const [aiLoading, setAiLoading] = useState(false)
  const [preferences, setPreferences] = useState<UserPreferences>(loadPreferences)

  const analysisControllerRef = useRef<AbortController | null>(null)
  const analysisSequenceRef = useRef(0)
  const panelSequenceRef = useRef(0)
  const currentTemplateIdRef = useRef<number | null>(null)
  const currentMarketHashRef = useRef('')
  const scrollTimerRef = useRef<number | null>(null)
  currentTemplateIdRef.current = analysis?.template_id ?? null
  currentMarketHashRef.current = analysis?.market_hash_name ?? ''

  useEffect(() => {
    if (!AUTH_ENABLED) return
    api.me().then(setUser).catch(() => undefined)
  }, [])

  useEffect(() => {
    if (AUTH_ENABLED) return
    setFavorites(loadLocalFavorites())
    setHistory(loadLocalHistory())
  }, [])

  useEffect(() => {
    if (!AUTH_ENABLED) return
    if (!user) {
      setFavorites([])
      return
    }
    let active = true
    api.favorites()
      .then((items) => { if (active) setFavorites(items) })
      .catch(() => { if (active) setFavorites([]) })
    return () => { active = false }
  }, [user])

  useEffect(() => savePreferences(preferences), [preferences])

  useEffect(() => {
    if (!analysis?.template_id) {
      setFavorited(false)
      setFavoriteBusy(false)
      return
    }
    if (!AUTH_ENABLED) {
      setFavorited(isLocalFavorited(analysis.market_hash_name || '', analysis.template_id))
      setFavoriteBusy(false)
      return
    }
    if (!user) {
      setFavorited(false)
      setFavoriteBusy(false)
      return
    }
    let active = true
    api.favoriteStatus(analysis.template_id)
      .then((value) => { if (active) setFavorited(value) })
      .catch(() => { if (active) setFavorited(false) })
    return () => { active = false }
  }, [analysis?.template_id, analysis?.market_hash_name, user])

  useEffect(() => () => {
    analysisControllerRef.current?.abort()
    panelSequenceRef.current += 1
    if (scrollTimerRef.current != null) {
      window.clearTimeout(scrollTimerRef.current)
    }
  }, [])

  useEffect(() => {
    const sync = analysis?.history_sync
    if (!analysisRequest || !sync || !['queued', 'running'].includes(sync.status)) return
    let active = true
    const timer = window.setTimeout(async () => {
      try {
        const nextSync = await api.historySync(analysisRequest.marketHashName)
        if (!active) return
        if (nextSync.status === 'completed') {
          const refreshed = await api.analyze(
            analysisRequest.keyword,
            analysisRequest.marketHashName,
          )
          if (active) setAnalysis(refreshed)
        } else {
          setAnalysis((current) => current ? { ...current, history_sync: nextSync } : current)
        }
      } catch {
        if (active) setAnalysis((current) => current?.history_sync ? { ...current, history_sync: { ...current.history_sync } } : current)
      }
    }, 2000)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [analysis?.history_sync, analysisRequest])

  async function runAnalysis(
    keyword = query.trim(),
    marketHashName = selectedHash,
    availableWears = wears,
    templateId = 0,
  ): Promise<void> {
    if (!keyword) return
    analysisControllerRef.current?.abort()
    const controller = new AbortController()
    analysisControllerRef.current = controller
    const sequence = ++analysisSequenceRef.current
    let timedOut = false
    let slowTimer: number | null = null
    const deadlineTimer = window.setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 9000)
    setLoading(true)
    setLoadingStatus(marketHashName ? '正在获取实时行情…' : '正在匹配饰品和磨损…')
    setError('')
    try {
      let resolvedKeyword = keyword
      let resolvedHash = marketHashName
      let resolvedWears = availableWears
      let resolvedTemplateId = templateId
      if (!resolvedHash) {
        const suggestions = await api.suggest(keyword, controller.signal)
        if (sequence !== analysisSequenceRef.current) return
        const item = suggestions.find((suggestion) => suggestion.name === keyword) || suggestions[0]
        if (item) {
          resolvedKeyword = item.name
          resolvedWears = item.wear_options || []
          // 用户输入的词里带了磨损（如「… (破损不堪)」）时，优先选中那一个，
          // 否则会退回列表默认的磨损，和用户意图不一致。
          const wearInQuery = resolvedWears.find(
            (wear) => wear.name && keyword.includes(wear.name),
          )
          resolvedHash = wearInQuery?.hash_name || item.hash_name || resolvedWears[0]?.hash_name || ''
          const selectedWear = resolvedWears.find((wear) => wear.hash_name === resolvedHash)
          resolvedTemplateId = selectedWear?.id || item.id
          setQuery(item.name)
          setWears(resolvedWears)
          setSelectedHash(resolvedHash)
        } else {
          // 无联想结果时将输入视作精确 market_hash_name，仍只请求一次行情。
          resolvedHash = keyword
        }
      }
      setLoadingStatus('正在获取 SteamDT 实时行情…')
      slowTimer = window.setTimeout(() => {
        if (sequence === analysisSequenceRef.current) {
          setLoadingStatus('行情源响应较慢，最多等待约 9 秒…')
        }
      }, 3000)
      const result = await api.analyze(
        resolvedKeyword,
        resolvedHash,
        { signal: controller.signal, templateId: resolvedTemplateId },
      )
      if (sequence !== analysisSequenceRef.current) return
      setAnalysis(result)
      setQuery(result.name)
      setActiveView('market')
      const resultHash = result.market_hash_name || resolvedHash
      setSelectedHash(resultHash)
      setAnalysisRequest({ keyword: resolvedKeyword, marketHashName: resultHash, templateId: result.template_id })
      if (!AUTH_ENABLED) {
        addLocalHistory({
          keyword: resolvedKeyword,
          display_name: result.name,
          market_hash_name: resultHash,
          image_url: result.image_url,
        })
        setHistory(loadLocalHistory())
      }
      if (scrollTimerRef.current != null) window.clearTimeout(scrollTimerRef.current)
      scrollTimerRef.current = window.setTimeout(() => {
        document.getElementById('result')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 150)
    } catch (requestError) {
      if (sequence !== analysisSequenceRef.current) return
      if (timedOut) {
        setAnalysis(null)
        setError('行情服务响应超时（约 9 秒），请稍后重试')
        return
      }
      if (controller.signal.aborted) return
      const message = formatError(requestError)
      setAnalysis(null)
      setError(message)
    } finally {
      window.clearTimeout(deadlineTimer)
      if (slowTimer != null) window.clearTimeout(slowTimer)
      if (sequence === analysisSequenceRef.current) {
        setLoading(false)
        setLoadingStatus('')
        if (analysisControllerRef.current === controller) analysisControllerRef.current = null
      }
    }
  }

  function changeQuery(value: string) {
    setQuery(value)
    setSelectedHash('')
    setWears([])
  }

  function selectSuggestion(item: Suggestion) {
    const availableWears = item.wear_options || []
    const hashName = item.hash_name || availableWears[0]?.hash_name || ''
    const selectedWear = availableWears.find((wear) => wear.hash_name === hashName)
    setQuery(item.name)
    setWears(availableWears)
    setSelectedHash(hashName)
    void runAnalysis(item.name, hashName, availableWears, selectedWear?.id || item.id)
  }

  async function selectExample(keyword: string) {
    changeQuery(keyword)
    await runAnalysis(keyword, '', [])
  }

  async function logout() {
    try {
      await api.logout()
    } finally {
      setUser(null)
      setPanel(null)
      setFavorited(false)
    }
  }

  function closePanel() {
    panelSequenceRef.current += 1
    setPanel(null)
    setPanelLoading(false)
  }

  async function openPanel(kind: 'history' | 'favorites') {
    if (panel === kind) {
      closePanel()
      return
    }
    setUtilityPanel(null)
    setPanel(kind)
    if (!AUTH_ENABLED) {
      if (kind === 'history') setHistory(loadLocalHistory())
      else setFavorites(loadLocalFavorites())
      setPanelLoading(false)
      return
    }
    const sequence = ++panelSequenceRef.current
    setPanelLoading(true)
    try {
      if (kind === 'history') setHistory(await api.history())
      else setFavorites(await api.favorites())
    } catch (requestError) {
      if (sequence === panelSequenceRef.current) setError(formatError(requestError))
    } finally {
      if (sequence === panelSequenceRef.current) setPanelLoading(false)
    }
  }

  function replay(item: HistoryItem) {
    closePanel()
    setQuery(item.display_name || item.keyword)
    setWears([])
    setSelectedHash(item.market_hash_name || '')
    void runAnalysis(item.keyword, item.market_hash_name || '', [])
  }

  function openSearch() {
    analysisControllerRef.current?.abort()
    analysisControllerRef.current = null
    analysisSequenceRef.current += 1
    panelSequenceRef.current += 1
    setLoading(false)
    setError('')
    setPanel(null)
    setPanelLoading(false)
    setUtilityPanel(null)
    setActiveView('search')
    window.history.replaceState(null, '', '#search')
    if (scrollTimerRef.current != null) window.clearTimeout(scrollTimerRef.current)
    scrollTimerRef.current = window.setTimeout(() => {
      document.getElementById('search')?.scrollIntoView({ block: 'start' })
      if (!APP_SHELL) document.querySelector<HTMLInputElement>('input[name="cs2-item-query"]')?.focus()
    }, 0)
  }

  function openMarket() {
    setPanel(null)
    setUtilityPanel(null)
    setActiveView(analysis ? 'market' : 'search')
    window.history.replaceState(null, '', analysis ? '#result' : '#search')
  }

  function openOpportunities() {
    analysisControllerRef.current?.abort()
    analysisControllerRef.current = null
    analysisSequenceRef.current += 1
    setLoading(false)
    setError('')
    setPanel(null)
    setUtilityPanel(null)
    setActiveView('opportunities')
    window.history.replaceState(null, '', '#opportunities')
  }

  function openValve() {
    analysisControllerRef.current?.abort()
    analysisControllerRef.current = null
    analysisSequenceRef.current += 1
    setLoading(false)
    setError('')
    setPanel(null)
    setUtilityPanel(null)
    setActiveView('valve')
    window.history.replaceState(null, '', '#valve')
  }

  function selectOpportunity(item: Opportunity) {
    setQuery(item.name)
    setWears([])
    setSelectedHash(item.market_hash_name)
    setActiveView('market')
    window.history.replaceState(null, '', '#result')
    void runAnalysis(item.name, item.market_hash_name, [], item.template_id)
  }

  async function favoriteOpportunity(item: Opportunity) {
    if (!AUTH_ENABLED) {
      toggleLocalFavorite({
        template_id: item.template_id,
        name: item.name,
        current_price: item.current_price ?? 0,
        steam_price: 0,
        market_hash_name: item.market_hash_name,
        image_url: item.image_url,
      })
      setFavorites(loadLocalFavorites())
      return
    }
    if (!user) return
    const existingFavorite = favorites.find((favorite) =>
      (item.template_id > 0 && favorite.template_id === item.template_id)
      || favorite.market_hash_name === item.market_hash_name,
    )
    if (existingFavorite) {
      await api.removeFavorite(existingFavorite.template_id)
      setFavorites((current) => current.filter((favorite) => favorite.template_id !== existingFavorite.template_id))
      return
    }
    const saved = await api.addFavorite({
      template_id: item.template_id,
      name: item.name,
      current_price: item.current_price ?? 0,
      steam_price: 0,
      market_hash_name: item.market_hash_name,
    })
    setFavorites((current) => [{
      template_id: saved.template_id,
      name: item.name,
      current_price: item.current_price ?? 0,
      steam_price: 0,
      market_hash_name: item.market_hash_name,
      image_url: item.image_url,
      added_at: new Date().toLocaleString('zh-CN'),
    }, ...current.filter((favorite) =>
      favorite.template_id !== saved.template_id
      && favorite.market_hash_name !== item.market_hash_name,
    )])
  }

  function openUtilityPanel(kind: 'settings' | 'help') {
    panelSequenceRef.current += 1
    setPanel(null)
    setPanelLoading(false)
    setUtilityPanel((current) => current === kind ? null : kind)
  }

  async function clearSearchHistory() {
    if (!AUTH_ENABLED) {
      clearLocalHistory()
      setHistory([])
      return
    }
    await api.clearHistory()
    setHistory([])
  }

  function replayFavorite(item: Favorite) {
    closePanel()
    if (!item.market_hash_name) {
      void selectExample(item.name)
      return
    }
    setQuery(item.name)
    setWears([])
    setSelectedHash(item.market_hash_name)
    void runAnalysis(item.name, item.market_hash_name, [], item.template_id)
  }

  async function toggleFavorite() {
    if (!analysis) return
    if (!AUTH_ENABLED) {
      const next = toggleLocalFavorite({
        template_id: analysis.template_id,
        name: analysis.name,
        current_price: analysis.current_price,
        steam_price: analysis.steam_price || 0,
        market_hash_name: analysis.market_hash_name || '',
        image_url: analysis.image_url,
      })
      setFavorited(next)
      setFavorites(loadLocalFavorites())
      return
    }
    if (!user) {
      setAuthMode('login')
      return
    }
    const originalTemplateId = analysis.template_id
    const marketHashName = analysis.market_hash_name || ''
    let templateId = originalTemplateId
    const wasFavorited = favorited
    setFavoriteBusy(true)
    try {
      if (wasFavorited) {
        await api.removeFavorite(templateId)
        if (currentTemplateIdRef.current === templateId) setFavorited(false)
      } else {
        const saved = await api.addFavorite({
          template_id: templateId,
          name: analysis.name,
          current_price: analysis.current_price,
          steam_price: analysis.steam_price || 0,
          market_hash_name: marketHashName,
        })
        templateId = saved.template_id
        if (currentMarketHashRef.current === marketHashName) {
          currentTemplateIdRef.current = templateId
          setAnalysis((current) => current?.market_hash_name === marketHashName
            ? { ...current, template_id: templateId }
            : current)
          setFavorited(true)
        }
      }
    } catch (requestError) {
      setError(formatError(requestError))
    } finally {
      if (currentMarketHashRef.current === marketHashName) setFavoriteBusy(false)
    }
  }

  async function retryHistorySync() {
    if (!analysisRequest) return
    try {
      const sync = await api.retryHistorySync(analysisRequest.marketHashName)
      setAnalysis((current) => current ? { ...current, history_sync: sync } : current)
    } catch (requestError) {
      setError(formatError(requestError))
    }
  }

  async function requestAiReport(personalKey?: string) {
    if (!analysisRequest || !analysis) return
    if (!analysis.ai_context_id) {
      setAnalysis((current) => current ? {
        ...current,
        ai_report: { status: 'error', error: '行情数据已过期，请重新查询后再分析。' },
      } : current)
      return
    }
    setAiLoading(true)
    try {
      const report = await api.aiAnalysis({
        contextId: analysis.ai_context_id,
        length: preferences.aiLength,
        perspective: preferences.aiPerspective,
        personalKey,
      })
      setAnalysis((current) => current ? { ...current, ai_report: report } : current)
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.code === 'ai_quota_exceeded') {
        const details = requestError.data as { quota?: import('./api/types').AiQuota } | undefined
        setAnalysis((current) => current ? {
          ...current,
          ai_report: {
            status: 'quota_exceeded',
            error: requestError.message,
            quota: details?.quota,
          },
        } : current)
        return
      }
      if (requestError instanceof ApiError && requestError.status === 401 && AUTH_ENABLED) {
        setAuthMode('login')
        return
      }
      setAnalysis((current) => current ? {
        ...current,
        ai_report: { status: 'error', error: formatError(requestError) },
      } : current)
    } finally {
      setAiLoading(false)
    }
  }

  const searchProps = {
    value: query,
    disabled: loading,
    user,
    onChange: changeQuery,
    onSubmit: () => void runAnalysis(),
    onSelect: selectSuggestion,
    onRecentSelect: replay,
  }

  return (
    <TooltipProvider>
      <AppShell
        user={user}
        onOpenHistory={() => void openPanel('history')}
        onOpenFavorites={() => void openPanel('favorites')}
        onOpenSearch={openSearch}
        onOpenMarket={openMarket}
        onOpenOpportunities={openOpportunities}
        onOpenValve={openValve}
        onOpenSettings={() => openUtilityPanel('settings')}
        onOpenHelp={() => openUtilityPanel('help')}
        activeView={activeView}
        bare={APP_SHELL && (activeView === 'search' || (activeView === 'market' && Boolean(analysis)))}
        headerSearch={activeView === 'market' ? <SearchBar {...searchProps} compact autoFocus={false} /> : undefined}
        onOpenLogin={() => setAuthMode('login')}
        onOpenRegister={() => setAuthMode('register')}
        onLogout={() => void logout()}
      >
        {activeView === 'search' && APP_SHELL && (
          <AppSearchPage
            value={query}
            loading={loading}
            user={user}
            examples={['M4A1-S | 印花集', 'AWP | 二西莫夫', 'AK-47 | 红线']}
            onChange={changeQuery}
            onSubmit={() => void runAnalysis()}
            onSelect={selectSuggestion}
            onRecentSelect={replay}
            onExampleSelect={(keyword) => void selectExample(keyword)}
            onPickItem={(name, marketHashName) => {
              setQuery(name)
              setSelectedHash(marketHashName)
              setWears([])
              void runAnalysis(name, marketHashName, [], 0)
            }}
          />
        )}

        {activeView === 'search' && !APP_SHELL && (
          <SearchSection
            {...searchProps}
            loading={loading}
            loadingStatus={loadingStatus}
            error={error}
            onExampleSelect={(keyword) => void selectExample(keyword)}
            onPickItem={(name, marketHashName) => {
              setQuery(name)
              setSelectedHash(marketHashName)
              setWears([])
              void runAnalysis(name, marketHashName, [], 0)
            }}
          />
        )}

        {activeView === 'market' && <section id="result">
          {loading && (
            <div className="space-y-3" aria-live="polite">
              <p className="text-sm text-muted-foreground">{loadingStatus || '正在获取行情…'}</p>
              <Skeleton className="h-80 w-full" />
            </div>
          )}
          {!loading && error && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>分析请求失败</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {!loading && !error && !analysis && (
            <p className="sr-only">输入饰品名称开始分析</p>
          )}
          {!loading && analysis && APP_SHELL && (
            <AppProductPage
              analysis={analysis}
              wears={wears}
              selectedHash={selectedHash}
              favorited={favorited}
              favoriteBusy={favoriteBusy}
              aiLoading={aiLoading}
              trendRange={preferences.trendRange}
              showListingCount={preferences.showListingCount}
              onWearSelect={(wear) => {
                setSelectedHash(wear.hash_name)
                void runAnalysis(query.trim(), wear.hash_name, wears, wear.id)
              }}
              onToggleFavorite={() => void toggleFavorite()}
              onRequestAi={(personalKey) => void requestAiReport(personalKey)}
              onRetrySync={() => void retryHistorySync()}
              onBack={openSearch}
            />
          )}
          {!loading && analysis && !APP_SHELL && (
            <Suspense fallback={<Skeleton className="h-80 w-full" />}>
              <AnalysisResults
                analysis={analysis}
                user={user}
                wears={wears}
                selectedHash={selectedHash}
                favorited={favorited}
                favoriteBusy={favoriteBusy}
                onWearSelect={(wear) => {
                  setSelectedHash(wear.hash_name)
                  void runAnalysis(query.trim(), wear.hash_name, wears, wear.id)
                }}
                onToggleFavorite={() => void toggleFavorite()}
                onRetrySync={() => void retryHistorySync()}
                aiLoading={aiLoading}
                trendRange={preferences.trendRange}
                showListingCount={preferences.showListingCount}
                onRequestAi={(personalKey) => void requestAiReport(personalKey)}
              />
            </Suspense>
          )}
        </section>}

        {activeView === 'opportunities' && (
          <Suspense fallback={<Skeleton className="h-[32rem] w-full" />}>
            <OpportunityPage
              user={user}
              favoriteTemplateIds={new Set(favorites.map((favorite) => favorite.template_id))}
              favoriteMarketHashNames={new Set(favorites.flatMap((favorite) => favorite.market_hash_name ? [favorite.market_hash_name] : []))}
              onSelect={selectOpportunity}
              onFavorite={favoriteOpportunity}
            />
          </Suspense>
        )}

        {activeView === 'valve' && (
          <Suspense fallback={<Skeleton className="h-[32rem] w-full" />}>
            <ValvePanel />
          </Suspense>
        )}

      </AppShell>

      {AUTH_ENABLED && authMode && !APP_SHELL && (
        <Suspense fallback={null}>
          <AuthDialog
            key={authMode}
            mode={authMode}
            onClose={() => setAuthMode(null)}
            onModeChange={setAuthMode}
            onSuccess={(nextUser) => {
              setUser(nextUser)
              setAuthMode(null)
            }}
          />
        </Suspense>
      )}

      {panel && (
        <Suspense fallback={null}>
          <ActivitySheet
            kind={panel}
            history={history}
            favorites={favorites}
            loading={panelLoading}
            onClose={closePanel}
            onHistorySelect={replay}
            onFavoriteSelect={replayFavorite}
          />
        </Suspense>
      )}

      <SettingsSheet
        open={utilityPanel === 'settings'}
        user={user}
        preferences={preferences}
        onOpenChange={(open) => { if (!open) setUtilityPanel(null) }}
        onPreferencesChange={setPreferences}
        onClearHistory={clearSearchHistory}
      />
      <HelpSheet
        open={utilityPanel === 'help'}
        onOpenChange={(open) => { if (!open) setUtilityPanel(null) }}
      />
      {user?.must_change_password && (
        <PasswordChangeDialog
          required
          onClose={() => undefined}
          onSuccess={() => {
            setUser((current) => current ? { ...current, must_change_password: false } : current)
          }}
        />
      )}
    </TooltipProvider>
  )
}

export default App
