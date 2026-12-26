import { useEffect, useRef, useState } from 'react'
import { api } from '../api'

export default function ProfileDialog({ open, user, onClose, onSave }) {
  const ref = useRef(null)
  const inputRef = useRef(null)
  const [name, setName] = useState(user?.name || '')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (open) {
      setName(user?.name || '')
      setErr('')
    }
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal?.() ?? d.setAttribute('open', '')
    if (open) inputRef.current?.focus()
    if (!open && d.open) d.close?.()
  }, [open, user?.name])

  async function submit(e) {
    e.preventDefault()
    const clean = name.trim()
    if (!clean) {
      setErr('Enter a username')
      return
    }
    setBusy(true)
    setErr('')
    try {
      const r = await api.updateProfile({ name: clean })
      onSave(r.user)
      onClose()
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog ref={ref} className="auth" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()} aria-labelledby="profile-title">
      <form onSubmit={submit}>
        <h2 id="profile-title">Manage profile</h2>
        <p className="lede">Update how your name appears in fan chat and on the prediction leaderboard.</p>
        {user?.email ? (
          <label>
            Email
            <input type="email" value={user.email} disabled readOnly />
          </label>
        ) : null}
        <label>
          Username
          <input ref={inputRef} required minLength={1} maxLength={60} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        {err ? <p className="note bad" role="alert">{err}</p> : null}
        <button className="btn primary wide" disabled={busy}>{busy ? 'Saving...' : 'Save changes'}</button>
        <button type="button" className="link muted" onClick={onClose}>Cancel</button>
      </form>
    </dialog>
  )
}
