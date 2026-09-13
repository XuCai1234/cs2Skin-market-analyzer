import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { api } from './api/client'
import type {
  Analysis,
  Favorite,
  HistoryItem,
  Suggestion,
  User,
  WearOption,
} from './api/types'
import { AppShell } from '@/components/layout/AppShell'
import { SearchSection } from '@/components/search/SearchSection'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { TooltipProvider } from '@/components/ui/tooltip'
import { formatError } from './utils/format'

const AiAnalysis = lazy(() => import('@/components/ai/AiAnalysis').then((module) => ({
  default: module.AiAnalysis,
})))
const AnalysisResults = lazy(() => import('./components/AnalysisResults').then((module) => ({
  default: module.AnalysisResults,
})))
const AuthDialog = lazy(() => import('@/components/auth/AuthDialog').then((module) => ({
  default: module.AuthDialog,
})))
const ActivitySheet = lazy(() => import('@/components/history/ActivitySheet').then((module) => ({
  default: module.ActivitySheet,
})))

interface AnalysisRequest {
  keyword: string
  marketHashName: string
  templateId: number
}

function App() {
  const [query, setQuery] = useState('')
  const [wears, setWears] = useState<WearOption[]>([])
  const [selectedHash, setSelectedHash] = useState('')
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [analysisRequest, setAnalysisRequest] = useState<AnalysisRequest | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [user, setUser] = useState<User | null>(null)
  const [authMode, setAuthMode] = useState<'login' | 'register' | null>(null)
  const [panel, setPanel] = useState<'history' | 'favorites' | null>(null)
  const [panelLoading, setPanelLoading] = useState(false)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [favorites, setFavorites] = useState<Favorite[]>([])
  const [favorited, setFavorited] = useState(false)
  const [favoriteBusy, setFavoriteBusy] = useState(false)
  const [aiLoading, setAiLoading] = useState(false)

  const analysisControllerRef = useRef<AbortController | null>(null)
  const analysisSequenceRef = useRef(0)
  const panelSequenceRef = useRef(0)
  const currentTemplateIdRef = useRef<number | null>(null)
  const scrollTimerRef = useRef<number | null>(null)
  currentTemplateIdRef.current = analysis?.template_id ?? null

  useEffect(() => {
    api.me().then(setUser).catch(() => undefined)
  }, [])

  useEffect(() => {
    if (!user || !analysis?.template_id) {
      setFavorited(false)
      setFavoriteBusy(false)
      return
    }
    let active = true
    api.favoriteStatus(analysis.template_id)
      .then((value) => { if (active) setFavorited(value) })
      .catch(() => { if (active) setFavorited(false) })
    return () => { active = false }
  }, [analysis?.template_id, user])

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
    tried: string[] = [],
    templateId = 0,
  ): Promise<void> {
    if (!keyword) return
    analysisControllerRef.current?.abort()
    const controller = new AbortController()
    analysisControllerRef.current = controller
    const sequence = ++analysisSequenceRef.current
    setLoading(true)
    setError('')
    try {
      const result = await api.analyze(
        keyword,
        marketHashName,
        false,
        controller.signal,
        templateId,
      )
      if (sequence !== analysisSequenceRef.current) return
      setAnalysis(result)
      const resolvedHash = result.market_hash_name || marketHashName
      setSelectedHash(resolvedHash)
      setAnalysisRequest({ keyword, marketHashName: resolvedHash, templateId: result.template_id })
      if (scrollTimerRef.current != null) window.clearTimeout(scrollTimerRef.current)
      scrollTimerRef.current = window.setTimeout(() => {
        document.getElementById('result')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 150)
    } catch (requestError) {
      if (controller.signal.aborted || sequence !== analysisSequenceRef.current) return
      const message = formatError(requestError)
      const attempted = marketHashName ? [...tried, marketHashName] : tried
      const fallback = message.includes('SteamDT 未返回有效行情')
        ? availableWears.find((wear) => wear.hash_name && !attempted.includes(wear.hash_name))
        : undefined
      if (fallback) {
        setSelectedHash(fallback.hash_name)
        await runAnalysis(keyword, fallback.hash_name, availableWears, attempted, fallback.id)
        return
      }
      setAnalysis(null)
      setError(message)
    } finally {
      if (sequence === analysisSequenceRef.current) {
        setLoading(false)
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
    void runAnalysis(item.name, hashName, availableWears, [], selectedWear?.id || item.id)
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
    const sequence = ++panelSequenceRef.current
    setPanel(kind)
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

  function replay(keyword: string) {
    closePanel()
    setQuery(keyword)
    setWears([])
    setSelectedHash('')
    void runAnalysis(keyword, '', [])
  }

  async function toggleFavorite() {
    if (!analysis || analysis.template_id <= 0) return
    const templateId = analysis.template_id
    const wasFavorited = favorited
    setFavoriteBusy(true)
    try {
      if (wasFavorited) {
        await api.removeFavorite(templateId)
        if (currentTemplateIdRef.current === templateId) setFavorited(false)
      } else {
        await api.addFavorite({
          template_id: templateId,
          name: analysis.name,
          current_price: analysis.current_price,
          steam_price: analysis.steam_price || 0,
          market_hash_name: analysis.market_hash_name,
        })
        if (currentTemplateIdRef.current === templateId) setFavorited(true)
      }
    } catch (requestError) {
      setError(formatError(requestError))
    } finally {
      if (currentTemplateIdRef.current === templateId) setFavoriteBusy(false)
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

  async function requestAiReport() {
    if (!analysisRequest) return
    setAiLoading(true)
    try {
      const result = await api.analyze(
        analysisRequest.keyword,
        analysisRequest.marketHashName,
        true,
        undefined,
        analysisRequest.templateId,
      )
      setAnalysis(result)
    } catch (requestError) {
      setAnalysis((current) => current ? {
        ...current,
        ai_report: { status: 'error', error: formatError(requestError) },
      } : current)
    } finally {
      setAiLoading(false)
    }
  }

  return (
    <TooltipProvider>
      <AppShell
        user={user}
        onOpenHistory={() => void openPanel('history')}
        onOpenFavorites={() => void openPanel('favorites')}
        onOpenLogin={() => setAuthMode('login')}
        onOpenRegister={() => setAuthMode('register')}
        onLogout={() => void logout()}
      >
        <SearchSection
          value={query}
          loading={loading}
          error={error}
          onChange={changeQuery}
          onSubmit={() => void runAnalysis()}
          onSelect={selectSuggestion}
        />

        <section id="result" className="space-y-5">
          {!loading && !error && !analysis && (
            <Card className="border-dashed bg-card/55">
              <CardContent className="flex min-h-72 flex-col items-center justify-center px-6 text-center">
                <img className="mb-5 h-24 w-auto opacity-80 sm:h-28" src="/empty-weapon.webp" alt="AK-47" />
                <h2 className="text-lg font-semibold">输入饰品名称开始分析</h2>
                <p className="mt-1 text-sm text-muted-foreground">
                  支持模糊搜索 · 多平台比价 · 趋势分析 · 风险评估
                </p>
              </CardContent>
            </Card>
          )}
          {!loading && analysis && (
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
                  void runAnalysis(query.trim(), wear.hash_name, wears, [], wear.id)
                }}
                onToggleFavorite={() => void toggleFavorite()}
                onRetrySync={() => void retryHistorySync()}
              />
            </Suspense>
          )}
        </section>

        {analysis?.v5 && (
          <Suspense fallback={<Skeleton className="h-40 w-full" />}>
            <AiAnalysis
              report={analysis.ai_report}
              loading={aiLoading}
              onRequest={() => void requestAiReport()}
            />
          </Suspense>
        )}
      </AppShell>

      {authMode && (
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
            onSelect={replay}
          />
        </Suspense>
      )}
    </TooltipProvider>
  )
}

export default App
