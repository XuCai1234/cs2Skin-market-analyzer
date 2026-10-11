import { useState, type FormEvent } from 'react'
import { LogIn, UserPlus } from 'lucide-react'
import { api } from '@/api/client'
import type { User } from '@/api/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { formatError } from '@/utils/format'

interface Props {
  mode: 'login' | 'register'
  onClose: () => void
  onModeChange: (mode: 'login' | 'register') => void
  onSuccess: (user: User) => void
}

export function AuthDialog({ mode, onClose, onModeChange, onSuccess }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [captcha, setCaptcha] = useState('')
  const [captchaNonce, setCaptchaNonce] = useState(() => Date.now())
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const isLogin = mode === 'login'

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!username.trim() || !password.trim() || (!isLogin && !captcha.trim())) {
      setError(isLogin ? '请填写用户名和密码' : '请填写用户名、密码和验证码')
      return
    }
    setSubmitting(true)
    setError('')
    try {
      onSuccess(await api.authenticate(mode, username.trim(), password, captcha.trim()))
    } catch (requestError) {
      setError(formatError(requestError))
      if (!isLogin) {
        setCaptcha('')
        setCaptchaNonce(Date.now())
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent>
        <form onSubmit={submit} className="contents">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              {isLogin ? <LogIn className="size-4" /> : <UserPlus className="size-4" />}
              {isLogin ? '登录 CS2饰品哨兵' : '创建账户'}
            </DialogTitle>
            <DialogDescription>
              {isLogin ? '登录后可使用收藏和历史记录。' : '注册后将自动登录当前账户。'}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3">
            <label className="grid gap-1.5 text-sm">
              <span>用户名</span>
              <Input
                autoFocus
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                name="username"
                autoComplete="username"
                placeholder="请输入用户名"
              />
            </label>
            {!isLogin && (
              <div className="grid gap-1.5 text-sm">
                <span>验证码</span>
                <div className="flex items-center gap-2">
                  <Input
                    value={captcha}
                    onChange={(event) => setCaptcha(event.target.value.toUpperCase())}
                    name="captcha"
                    autoComplete="off"
                    maxLength={5}
                    placeholder="输入图中字符"
                    className="uppercase"
                  />
                  <button
                    type="button"
                    className="shrink-0 overflow-hidden rounded-md border border-border"
                    onClick={() => { setCaptcha(''); setCaptchaNonce(Date.now()) }}
                    title="点击刷新验证码"
                  >
                    <img
                      src={api.captchaUrl(captchaNonce)}
                      alt="注册验证码，点击可刷新"
                      className="h-10 w-[120px] object-cover"
                    />
                  </button>
                </div>
              </div>
            )}
            <label className="grid gap-1.5 text-sm">
              <span>密码</span>
              <Input
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                name="password"
                type="password"
                autoComplete={isLogin ? 'current-password' : 'new-password'}
                placeholder="请输入密码"
              />
            </label>
            {error && <p className="text-sm text-destructive">{error}</p>}
            <button
              type="button"
              className="text-left text-xs text-primary hover:underline"
              onClick={() => {
                setError('')
                setCaptcha('')
                setCaptchaNonce(Date.now())
                onModeChange(isLogin ? 'register' : 'login')
              }}
            >
              {isLogin ? '没有账号？去注册' : '已有账号？去登录'}
            </button>
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>取消</Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? '提交中…' : isLogin ? '登录' : '注册'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
