import { useState } from 'react'
import { api } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { formatError } from '@/utils/format'

export function PasswordChangeDialog({ required = false, onClose, onSuccess }: {
  required?: boolean
  onClose?: () => void
  onSuccess: () => void
}) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (newPassword.length < 8) { setError('新密码至少8个字符'); return }
    if (newPassword !== confirmation) { setError('两次输入的新密码不一致'); return }
    setBusy(true); setError('')
    try {
      await api.changePassword(currentPassword, newPassword)
      onSuccess()
    } catch (reason) { setError(formatError(reason)) }
    finally { setBusy(false) }
  }

  return <div className="fixed inset-0 z-[100] grid place-items-center bg-black/70 p-4">
    <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-xl border border-border bg-card p-6 shadow-2xl">
      <div><h2 className="font-semibold">{required ? '必须修改临时密码' : '修改密码'}</h2><p className="mt-1 text-xs text-muted-foreground">新密码至少8个字符。修改后当前会话继续有效。</p></div>
      <Input type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} placeholder="当前密码或临时密码" autoComplete="current-password" autoFocus />
      <Input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="新密码" autoComplete="new-password" />
      <Input type="password" value={confirmation} onChange={(e) => setConfirmation(e.target.value)} placeholder="再次输入新密码" autoComplete="new-password" />
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex justify-end gap-2">{!required && <Button type="button" variant="outline" onClick={onClose}>取消</Button>}<Button type="submit" disabled={busy || !currentPassword || !newPassword || !confirmation}>{busy ? '修改中…' : '确认修改'}</Button></div>
    </form>
  </div>
}
