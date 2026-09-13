import { useState, type FormEvent } from 'react'
import { api } from '../api/client'
import type { User } from '../api/types'
import { formatError } from '../utils/format'

interface Props {
  mode: 'login' | 'register'
  onClose: () => void
  onModeChange: (mode: 'login' | 'register') => void
  onSuccess: (user: User) => void
}

export function AuthModal({ mode, onClose, onModeChange, onSuccess }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!username.trim() || !password.trim()) {
      setError('请填写用户名和密码')
      return
    }
    setSubmitting(true)
    setError('')
    try {
      onSuccess(await api.authenticate(mode, username.trim(), password))
    } catch (requestError) {
      setError(formatError(requestError))
    } finally {
      setSubmitting(false)
    }
  }

  const isLogin = mode === 'login'
  return (
    <div className="modal-overlay" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <div className="modal-box">
        <h2>{isLogin ? '登录' : '注册'}</h2>
        <form autoComplete="on" onSubmit={submit}>
          <input
            autoFocus
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            name="username"
            type="text"
            placeholder="用户名"
            autoComplete="username"
          />
          <input
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            name="password"
            type="password"
            placeholder="密码"
            autoComplete={isLogin ? 'current-password' : 'new-password'}
          />
          <div className="modal-actions">
            <button className="nav-btn primary" disabled={submitting} type="submit">
              {submitting ? '提交中…' : isLogin ? '登录' : '注册'}
            </button>
            <button className="nav-btn" type="button" onClick={onClose}>取消</button>
          </div>
        </form>
        <div className="modal-switch">
          <span>{isLogin ? '没有账号？' : '已有账号？'}</span>
          <button type="button" className="link-button" onClick={() => {
            setError('')
            onModeChange(isLogin ? 'register' : 'login')
          }}>
            {isLogin ? '去注册' : '去登录'}
          </button>
        </div>
        <div className="modal-error">{error}</div>
      </div>
    </div>
  )
}
