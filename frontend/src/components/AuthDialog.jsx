import { useEffect, useRef, useState } from 'react'
import { api, setToken } from '../api'

export default function AuthDialog({ open, onClose, onAuth }) {
  const ref = useRef(null)
  const [mode, setMode] = useState('login')
  const [f, setF] = useState({ name: '', email: '', password: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal?.() ?? d.setAttribute('open', '')
    if (!open && d.open) d.close?.()
  }, [open])

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setErr('')
    try {
      const r = mode === 'login' ? await api.login({ email: f.email, password: f.password }) : await api.signup(f)
      setToken(r.token)
      onAuth(r.user)
      onClose()
    } catch (ex) { setErr(ex.message) } finally { setBusy(false) }
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  return (
    <dialog ref={ref} className="auth" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()} aria-labelledby="auth-title">
      <form onSubmit={submit}>
        <h2 id="auth-title">{mode === 'login' ? 'Log in to Krikbuzz' : 'Create your account'}</h2>
        <p className="lede">Predict overs, climb the leaderboard and chat with other fans.</p>
        {mode === 'signup' ? (<label>Name<input required autoComplete="name" value={f.name} onChange={set('name')} /></label>) : null}
        <label>Email<input required type="email" autoComplete="email" value={f.email} onChange={set('email')} /></label>
        <label>Password<input required type="password" minLength={6} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={f.password} onChange={set('password')} /></label>
        {err ? <p className="note bad" role="alert">{err}</p> : null}
        <button className="btn primary wide" disabled={busy}>{mode === 'login' ? 'Log in' : 'Create account'}</button>
        <button type="button" className="link" onClick={() => { setMode(mode === 'login' ? 'signup' : 'login'); setErr('') }}>
          {mode === 'login' ? 'New here? Create an account' : 'Have an account? Log in'}
        </button>
        <button type="button" className="link muted" onClick={onClose}>Not now</button>
      </form>
    </dialog>
  )
}
