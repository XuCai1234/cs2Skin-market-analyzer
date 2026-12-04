import { useCallback, useEffect, useMemo, useState } from 'react'
import { Activity, ArrowLeft, BarChart3, LogOut, RefreshCw, Shield, Users } from 'lucide-react'
import { api, ApiError } from '@/api/client'
import {
  adminApi,
  type AdminHealth,
  type AdminOverview,
  type AdminUser,
  type AuditEntry,
  type Page,
} from '@/api/admin'

type View = 'overview' | 'users' | 'health' | 'audit'
type Action = { type: 'suspend' | 'activate' | 'reset' | 'delete'; user: AdminUser }

const inputClass = 'h-10 rounded-lg border border-border bg-background px-3 text-sm outline-none focus:border-primary'
const buttonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-border px-3 text-sm hover:bg-accent disabled:opacity-50'

function formatTime(value: string | null | undefined) {
  if (!value) return '—'
  const normalized = /Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value.replace(' ', 'T')}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
}

function Login({ onSuccess }: { onSuccess: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true); setError('')
    try {
      await api.authenticate('login', username.trim(), password)
      onSuccess()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '登录失败')
    } finally { setBusy(false) }
  }

  return <main className="grid min-h-screen place-items-center bg-background p-4 text-foreground">
    <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-border bg-card p-7 shadow-2xl">
      <div className="flex items-center gap-3"><Shield className="text-primary" /><div><h1 className="font-semibold">管理员登录</h1><p className="text-xs text-muted-foreground">CS2饰品哨兵管理后台</p></div></div>
      <input className={`${inputClass} w-full`} value={username} onChange={(e) => setUsername(e.target.value)} placeholder="管理员账号" autoComplete="username" autoFocus />
      <input className={`${inputClass} w-full`} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="密码" type="password" autoComplete="current-password" />
      {error && <p className="text-sm text-destructive">{error}</p>}
      <button className="h-10 w-full rounded-lg bg-primary text-sm font-medium text-primary-foreground disabled:opacity-50" disabled={busy || !username.trim() || !password}>{busy ? '登录中…' : '登录'}</button>
      <a className="block text-center text-xs text-muted-foreground hover:text-foreground" href="/">返回用户页面</a>
    </form>
  </main>
}

function StatCard({ label, value }: { label: string; value: number }) {
  return <div className="rounded-xl border border-border bg-card p-4"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-2 text-2xl font-semibold">{value.toLocaleString()}</p></div>
}

function Overview({ data }: { data: AdminOverview }) {
  const maxSearches = Math.max(...data.trend.map((item) => item.searches), 1)
  return <div className="space-y-5">
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
      <StatCard label="总用户" value={data.totals.users} /><StatCard label="已封禁" value={data.totals.suspended_users} />
      <StatCard label="总搜索" value={data.totals.searches} /><StatCard label="总收藏" value={data.totals.favorites} />
      <StatCard label="今日 AI 调用" value={data.totals.ai_today} /><StatCard label="失败同步" value={data.totals.failed_jobs} />
    </div>
    <section className="rounded-xl border border-border bg-card p-4"><h2 className="mb-4 text-sm font-medium">近 30 天搜索趋势</h2>
      <div className="flex h-52 items-end gap-1 overflow-hidden" aria-label="近30天搜索趋势">
        {data.trend.map((item) => <div key={item.day} className="group flex h-full min-w-1 flex-1 items-end" title={`${item.day}：${item.searches} 次搜索，${item.registrations} 位新用户`}>
          <div className="w-full rounded-t bg-primary/70 transition hover:bg-primary" style={{ height: `${Math.max(item.searches / maxSearches * 100, item.searches ? 4 : 1)}%` }} />
        </div>)}
      </div><div className="mt-2 flex justify-between text-xs text-muted-foreground"><span>{data.trend[0]?.day}</span><span>{data.trend.at(-1)?.day}</span></div>
    </section>
  </div>
}

function ActionDialog({ action, onClose, onDone }: { action: Action; onClose: () => void; onDone: (message?: string) => void }) {
  const [password, setPassword] = useState('')
  const [reason, setReason] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [error, setError] = useState('')
  const [temporary, setTemporary] = useState('')
  const [busy, setBusy] = useState(false)
  const labels = { suspend: '封禁用户', activate: '解除封禁', reset: '重置密码', delete: '永久删除' }

  async function submit() {
    setBusy(true); setError('')
    try {
      if (action.type === 'suspend') await adminApi.setStatus(action.user.id, 'suspended', reason, password)
      if (action.type === 'activate') await adminApi.setStatus(action.user.id, 'active', '', password)
      if (action.type === 'delete') await adminApi.deleteUser(action.user.id, confirmation, password)
      if (action.type === 'reset') {
        const result = await adminApi.resetPassword(action.user.id, password)
        setTemporary(result.temporary_password); setBusy(false); return
      }
      onDone(`${labels[action.type]}成功`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : '操作失败') }
    finally { setBusy(false) }
  }

  return <div className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4"><div className="w-full max-w-md space-y-4 rounded-xl border border-border bg-card p-6 shadow-2xl">
    <div><h2 className="font-semibold">{labels[action.type]}：{action.user.username}</h2><p className="mt-1 text-xs text-muted-foreground">此操作将写入审计日志。</p></div>
    {temporary ? <><p className="text-sm">临时密码仅显示一次，请安全地交给用户：</p><code className="block select-all rounded-lg bg-background p-3 text-primary">{temporary}</code><button className={`${buttonClass} w-full`} onClick={() => onDone('密码已重置')}>我已保存</button></> : <>
      {action.type === 'suspend' && <textarea className={`${inputClass} min-h-20 w-full py-2`} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="封禁原因（最多300字）" />}
      {action.type === 'delete' && <><p className="text-sm text-destructive">删除后无法恢复。请输入用户名 <b>{action.user.username}</b> 确认。</p><input className={`${inputClass} w-full`} value={confirmation} onChange={(e) => setConfirmation(e.target.value)} /></>}
      <input className={`${inputClass} w-full`} type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="输入管理员密码复核" autoComplete="current-password" />
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex justify-end gap-2"><button className={buttonClass} onClick={onClose}>取消</button><button className={`${buttonClass} ${action.type === 'delete' ? 'border-destructive bg-destructive text-white' : 'bg-primary text-primary-foreground'}`} disabled={busy || !password || (action.type === 'delete' && confirmation !== action.user.username)} onClick={submit}>{busy ? '处理中…' : '确认'}</button></div>
    </>}
  </div></div>
}

function UsersView({ data, query, status, onQuery, onStatus, onPage, onAction }: { data: Page<AdminUser>; query: string; status: string; onQuery: (v: string) => void; onStatus: (v: string) => void; onPage: (v: number) => void; onAction: (action: Action) => void }) {
  const pages = Math.max(Math.ceil(data.total / data.page_size), 1)
  return <div className="space-y-4"><div className="flex flex-wrap gap-2"><input className={`${inputClass} min-w-64`} value={query} onChange={(e) => onQuery(e.target.value)} placeholder="搜索用户名" /><select className={inputClass} value={status} onChange={(e) => onStatus(e.target.value)}><option value="">全部状态</option><option value="active">正常</option><option value="suspended">已封禁</option></select></div>
    <div className="overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full min-w-[900px] text-left text-sm"><thead className="border-b border-border text-xs text-muted-foreground"><tr>{['用户','状态','注册/登录','搜索','收藏','AI','操作'].map((h) => <th className="p-3" key={h}>{h}</th>)}</tr></thead><tbody>
      {data.items.map((user) => <tr key={user.id} className="border-b border-border/60 last:border-0"><td className="p-3"><div className="font-medium">{user.username}</div><div className="text-xs text-muted-foreground">#{user.id}{user.is_admin ? ' · 管理员' : ''}</div></td><td className="p-3"><span className={`rounded-full px-2 py-1 text-xs ${user.status === 'active' ? 'bg-emerald-500/15 text-emerald-400' : 'bg-destructive/15 text-destructive'}`}>{user.status === 'active' ? '正常' : '已封禁'}</span>{user.suspension_reason && <p className="mt-1 max-w-36 truncate text-xs text-muted-foreground" title={user.suspension_reason}>{user.suspension_reason}</p>}</td><td className="p-3 text-xs"><div>{formatTime(user.created_at)}</div><div className="text-muted-foreground">{formatTime(user.last_login_at)}</div></td><td className="p-3">{user.search_count}</td><td className="p-3">{user.fav_count}</td><td className="p-3">{user.ai_count}</td><td className="p-3">{user.is_admin ? '—' : <div className="flex flex-wrap gap-1"><button className={buttonClass} onClick={() => onAction({ type: user.status === 'active' ? 'suspend' : 'activate', user })}>{user.status === 'active' ? '封禁' : '解封'}</button><button className={buttonClass} onClick={() => onAction({ type: 'reset', user })}>改密</button><button className={`${buttonClass} text-destructive`} onClick={() => onAction({ type: 'delete', user })}>删除</button></div>}</td></tr>)}
      {!data.items.length && <tr><td className="p-8 text-center text-muted-foreground" colSpan={7}>没有符合条件的用户</td></tr>}
    </tbody></table></div><div className="flex items-center justify-between text-sm text-muted-foreground"><span>共 {data.total} 位用户</span><div className="flex items-center gap-2"><button className={buttonClass} disabled={data.page <= 1} onClick={() => onPage(data.page - 1)}>上一页</button><span>{data.page} / {pages}</span><button className={buttonClass} disabled={data.page >= pages} onClick={() => onPage(data.page + 1)}>下一页</button></div></div>
  </div>
}

const configLabels: Record<string, string> = {
  deepseek_configured: 'AI 分析服务',
  steamdt_configured: 'SteamDT 行情服务',
  price_collector_enabled: '自动价格采集',
  opportunity_collector_enabled: '自动机会榜采集',
}
const collectorLabels: Record<string, string> = {
  price_collector: '价格采集器',
  opportunity_collector: '机会榜采集器',
}
const statusLabels: Record<string, string> = {
  ok: '正常', running: '运行中', degraded: '部分失败', stopped: '已停止',
  disabled: '未启用', stale: '心跳异常',
}
const jobLabels: Record<string, string> = {
  completed: '已完成', queued: '排队中', running: '同步中', failed: '失败',
}

function HealthView({ data, onValveRefresh, valveBusy }: { data: AdminHealth; onValveRefresh?: () => void; valveBusy?: boolean }) {
  return <div className="grid gap-4 lg:grid-cols-2"><section className="rounded-xl border border-border bg-card p-4"><h2 className="mb-3 font-medium">基础状态</h2><dl className="space-y-2 text-sm"><div className="flex justify-between"><dt>数据库</dt><dd className="text-emerald-400">正常 · {(data.database.size_bytes / 1024 / 1024).toFixed(1)} MB</dd></div><div className="flex justify-between"><dt>最近行情数据</dt><dd>{formatTime(data.latest_market_snapshot_at)}</dd></div>{Object.entries(data.configuration).map(([key, value]) => <div className="flex justify-between" key={key}><dt>{configLabels[key] || key}</dt><dd>{value ? '已启用/已配置' : '未启用/未配置'}</dd></div>)}</dl></section>
    <section className="rounded-xl border border-border bg-card p-4"><h2 className="mb-3 font-medium">历史数据同步</h2><p className="mb-3 text-xs text-muted-foreground">统计饰品历史价格同步任务。</p><div className="grid grid-cols-2 gap-3">{Object.entries(data.history_jobs).map(([key, value]) => <StatCard key={key} label={jobLabels[key] || key} value={value} />)}{!Object.keys(data.history_jobs).length && <p className="text-sm text-muted-foreground">暂无任务</p>}</div><p className="mt-3 text-xs text-muted-foreground">落盘口径：同步历史 {data.history_job_sources?.sync ?? 0} 个 · 退化为 K 线 {data.history_job_sources?.kline ?? 0} 个</p>{data.history_sync?.open ? <p className="mt-1 text-xs text-amber-400">熔断中：连续 {data.history_sync.consecutive_failures} 次退化/失败，暂停自动重试 15 分钟</p> : data.history_sync ? <p className="mt-1 text-xs text-muted-foreground">同步队列 {data.history_sync.queue_depth} 个排队 · 连续失败 {data.history_sync.consecutive_failures} 次</p> : null}</section>
    <section className="rounded-xl border border-border bg-card p-4 lg:col-span-2"><h2 className="font-medium">自动采集状态</h2><p className="mb-3 mt-1 text-xs text-muted-foreground">定时更新价格和机会榜；未启用不会影响手动查询。</p><div className="grid gap-3 md:grid-cols-2">{data.collectors.map((item) => <div className="rounded-lg border border-border p-3" key={item.service_name}><div className="flex justify-between"><b className="text-sm">{collectorLabels[item.service_name] || item.service_name}</b><span className={item.effective_status === 'stale' ? 'text-destructive' : item.effective_status === 'ok' ? 'text-emerald-400' : item.effective_status === 'disabled' || item.effective_status === 'stopped' ? 'text-muted-foreground' : 'text-amber-400'}>{statusLabels[item.effective_status] || item.effective_status}</span></div><p className="mt-2 text-xs text-muted-foreground">最后报告：{formatTime(item.last_seen_at)}<br />最近完整成功：{formatTime(item.last_success_at)}</p>{item.last_error && <p className="mt-2 text-xs text-destructive">{item.last_error}</p>}{item.service_name === 'valve_monitor' && onValveRefresh && <button className={`${buttonClass} mt-2`} disabled={valveBusy} onClick={onValveRefresh}><RefreshCw className={valveBusy ? 'animate-spin' : ''} />立即采集</button>}</div>)}{!data.collectors.length && <p className="text-sm text-muted-foreground">尚无采集记录。未启用自动采集时属于正常情况。</p>}</div></section>
  </div>
}

function AuditView({ data }: { data: Page<AuditEntry> }) {
  return <div className="overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full min-w-[720px] text-left text-sm"><thead className="border-b border-border text-xs text-muted-foreground"><tr><th className="p-3">时间</th><th className="p-3">管理员</th><th className="p-3">动作</th><th className="p-3">目标</th><th className="p-3">IP</th><th className="p-3">详情</th></tr></thead><tbody>{data.items.map((item) => <tr className="border-b border-border/60" key={item.id}><td className="p-3">{formatTime(item.created_at)}</td><td className="p-3">{item.admin_username}</td><td className="p-3 font-mono text-xs">{item.action}</td><td className="p-3">{item.target_username || '—'}</td><td className="p-3">{item.ip_address}</td><td className="p-3 text-xs text-muted-foreground">{Object.entries(item.details).map(([k,v]) => `${k}: ${v}`).join('，') || '—'}</td></tr>)}{!data.items.length && <tr><td colSpan={6} className="p-8 text-center text-muted-foreground">暂无审计记录</td></tr>}</tbody></table></div>
}

export function AdminApp() {
  const [auth, setAuth] = useState<'loading' | 'guest' | 'forbidden' | 'ready'>('loading')
  const [view, setView] = useState<View>('overview')
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [users, setUsers] = useState<Page<AdminUser> | null>(null)
  const [health, setHealth] = useState<AdminHealth | null>(null)
  const [audit, setAudit] = useState<Page<AuditEntry> | null>(null)
  const [query, setQuery] = useState(''); const [status, setStatus] = useState(''); const [page, setPage] = useState(1)
  const [action, setAction] = useState<Action | null>(null); const [message, setMessage] = useState(''); const [error, setError] = useState(''); const [busy, setBusy] = useState(false)
  const [valveBusy, setValveBusy] = useState(false)

  const checkSession = useCallback(async () => { try { await adminApi.session(); setAuth('ready') } catch (cause) { setAuth(cause instanceof ApiError && cause.status === 403 ? 'forbidden' : 'guest') } }, [])
  useEffect(() => {
    let active = true
    adminApi.session()
      .then(() => { if (active) setAuth('ready') })
      .catch((cause) => { if (active) setAuth(cause instanceof ApiError && cause.status === 403 ? 'forbidden' : 'guest') })
    return () => { active = false }
  }, [])

  const load = useCallback(async () => {
    if (auth !== 'ready') return
    setBusy(true); setError('')
    try {
      if (view === 'overview') setOverview(await adminApi.overview())
      if (view === 'users') setUsers(await adminApi.users(page, query, status))
      if (view === 'health') setHealth(await adminApi.health())
      if (view === 'audit') setAudit(await adminApi.audit())
    } catch (cause) { setError(cause instanceof Error ? cause.message : '加载失败') }
    finally { setBusy(false) }
  }, [auth, page, query, status, view])
  useEffect(() => { const timer = window.setTimeout(() => void load(), view === 'users' ? 250 : 0); return () => clearTimeout(timer) }, [load, view])

  const triggerValveRefresh = useCallback(async () => {
    setValveBusy(true); setMessage(''); setError('')
    try {
      await adminApi.valveRefresh()
      setMessage('已触发一轮采集，约 30 秒后点「刷新」查看结果')
    } catch (cause) { setError(cause instanceof Error ? cause.message : '触发失败') }
    finally { setValveBusy(false) }
  }, [])

  const nav = useMemo(() => ([['overview','概览',BarChart3],['users','用户',Users],['health','运行状态',Activity],['audit','审计',Shield]] as const), [])
  if (auth === 'loading') return <div className="grid min-h-screen place-items-center bg-background text-muted-foreground">正在验证管理员身份…</div>
  if (auth === 'guest') return <Login onSuccess={() => void checkSession()} />
  if (auth === 'forbidden') return <div className="grid min-h-screen place-items-center bg-background p-4 text-foreground"><div className="text-center"><Shield className="mx-auto mb-3 size-10 text-destructive" /><h1 className="text-xl font-semibold">无管理员权限</h1><p className="mt-2 text-sm text-muted-foreground">当前账号不能访问管理后台。</p><a className={`${buttonClass} mt-5`} href="/">返回用户页面</a></div></div>

  return <div className="min-h-screen bg-background text-foreground"><header className="sticky top-0 z-20 border-b border-border bg-background/95 backdrop-blur"><div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3"><div className="flex items-center gap-2"><Shield className="text-primary" /><b>CS2饰品哨兵后台</b></div><div className="flex gap-2"><a href="/" className={buttonClass}><ArrowLeft />用户页面</a><button className={buttonClass} onClick={async () => { await api.logout(); setAuth('guest') }}><LogOut />退出</button></div></div></header>
    <div className="mx-auto grid max-w-7xl gap-5 p-4 md:grid-cols-[180px_1fr]"><nav className="flex gap-2 overflow-x-auto md:flex-col">{nav.map(([key,label,Icon]) => <button key={key} onClick={() => { setView(key); setMessage('') }} className={`flex min-w-fit items-center gap-2 rounded-lg px-3 py-2 text-sm ${view === key ? 'bg-primary text-primary-foreground' : 'hover:bg-accent'}`}><Icon className="size-4" />{label}</button>)}</nav><main className="min-w-0"><div className="mb-4 flex items-center justify-between"><div><h1 className="text-xl font-semibold">{nav.find(([key]) => key === view)?.[1]}</h1><p className="text-xs text-muted-foreground">时间按北京时间显示</p></div><button className={buttonClass} onClick={() => void load()} disabled={busy}><RefreshCw className={busy ? 'animate-spin' : ''} />刷新</button></div>{message && <p className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm text-emerald-400">{message}</p>}{error && <p className="mb-3 rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      {view === 'overview' && overview && <Overview data={overview} />}
      {view === 'users' && users && <UsersView data={users} query={query} status={status} onQuery={(v) => { setQuery(v); setPage(1) }} onStatus={(v) => { setStatus(v); setPage(1) }} onPage={setPage} onAction={setAction} />}
      {view === 'health' && health && <HealthView data={health} onValveRefresh={() => void triggerValveRefresh()} valveBusy={valveBusy} />}
      {view === 'audit' && audit && <AuditView data={audit} />}
      {busy && !overview && !users && !health && !audit && <p className="p-8 text-center text-muted-foreground">加载中…</p>}
    </main></div>{action && <ActionDialog action={action} onClose={() => setAction(null)} onDone={(text) => { setAction(null); setMessage(text || '操作成功'); void load() }} />}
  </div>
}
