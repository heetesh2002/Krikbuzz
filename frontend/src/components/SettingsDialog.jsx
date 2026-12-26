import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'

export default function SettingsDialog({ open, user, siteSettings, onSettingsChange, onClose }) {
  const ref = useRef(null)
  const [users, setUsers] = useState([])
  const [query, setQuery] = useState('')
  const [loadingUsers, setLoadingUsers] = useState(false)
  const [savingKey, setSavingKey] = useState('')
  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')

  const isAdmin = user?.role === 'admin'

  const loadUsers = useCallback(async () => {
    if (!isAdmin) return
    setLoadingUsers(true)
    setErr('')
    try {
      const r = await api.adminUsers()
      setUsers(r.users || [])
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setLoadingUsers(false)
    }
  }, [isAdmin])

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) {
      setQuery('')
      setErr('')
      setNotice('')
      d.showModal?.() ?? d.setAttribute('open', '')
      loadUsers()
    }
    if (!open && d.open) d.close?.()
  }, [open, loadUsers])

  async function toggleSetting(key) {
    if (!isAdmin || savingKey) return
    const next = !siteSettings[key]
    setSavingKey(key)
    setErr('')
    setNotice('')
    try {
      const updated = await api.updateSettings({ [key]: next })
      onSettingsChange(updated)
      const label = key === 'chat_enabled' ? 'Fan chat' : 'Predictions'
      setNotice(`${label} ${next ? 'enabled' : 'disabled'}.`)
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setSavingKey('')
    }
  }

  async function toggleBan(target) {
    if (!isAdmin || savingKey) return
    const next = !target.is_banned
    setSavingKey(`user-${target.id}`)
    setErr('')
    setNotice('')
    try {
      const r = await api.setUserBan(target.id, next)
      setUsers((prev) => prev.map((u) => (u.id === target.id ? r.user : u)))
      setNotice(`${target.name} has been ${next ? 'banned' : 'unbanned'}.`)
    } catch (ex) {
      setErr(ex.message)
    } finally {
      setSavingKey('')
    }
  }

  const filteredUsers = useMemo(() => {
    const q = query.trim().toLowerCase()
    const nonAdmin = users.filter((u) => u.role !== 'admin')
    if (!q) return nonAdmin
    return nonAdmin.filter((u) => u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q))
  }, [users, query])

  return (
    <dialog ref={ref} className="auth settings-dialog" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()} aria-labelledby="settings-title">
      <div className="settings-body">
        <div className="settings-head">
          <div>
            <h2 id="settings-title">Admin settings</h2>
            <p className="lede">Control live match features and manage user access.</p>
          </div>
          <span className="role-badge">Admin</span>
        </div>

        <section className="settings-section" aria-label="Feature controls">
          <h3>Match controls</h3>
          <div className="toggle-row">
            <div>
              <strong>Fan chat</strong>
              <small>Allow fans to send messages in live chat</small>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={siteSettings.chat_enabled}
              aria-label="Enable fan chat"
              className={`toggle-switch${siteSettings.chat_enabled ? ' on' : ''}`}
              disabled={savingKey === 'chat_enabled'}
              onClick={() => toggleSetting('chat_enabled')}
            >
              <span />
            </button>
          </div>
          <div className="toggle-row">
            <div>
              <strong>Over predictions</strong>
              <small>Allow fans to submit run range predictions</small>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={siteSettings.predictions_enabled}
              aria-label="Enable predictions"
              className={`toggle-switch${siteSettings.predictions_enabled ? ' on' : ''}`}
              disabled={savingKey === 'predictions_enabled'}
              onClick={() => toggleSetting('predictions_enabled')}
            >
              <span />
            </button>
          </div>
        </section>

        <section className="settings-section" aria-label="User moderation">
          <div className="settings-subhead">
            <h3>Ban or unban users</h3>
            <button type="button" className="link" onClick={loadUsers} disabled={loadingUsers}>
              {loadingUsers ? 'Refreshing...' : 'Refresh'}
            </button>
          </div>
          <label className="sr" htmlFor="user-search">Search users</label>
          <input
            id="user-search"
            type="search"
            placeholder="Search by name or email..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <ul className="user-list">
            {loadingUsers && users.length === 0 ? <li className="empty-inline">Loading users...</li> : null}
            {!loadingUsers && filteredUsers.length === 0 ? (
              <li className="empty-inline">{query ? 'No matching users found.' : 'No fan accounts registered yet.'}</li>
            ) : null}
            {filteredUsers.map((u) => (
              <li key={u.id} className="user-row">
                <div className="user-info">
                  <div className="user-name-line">
                    <strong>{u.name}</strong>
                    {u.is_banned ? <span className="ban-badge">Banned</span> : null}
                  </div>
                  <small>{u.email}</small>
                </div>
                <button
                  type="button"
                  className={`btn ${u.is_banned ? '' : 'danger-btn'}`}
                  disabled={savingKey === `user-${u.id}`}
                  onClick={() => toggleBan(u)}
                >
                  {u.is_banned ? 'Unban' : 'Ban'}
                </button>
              </li>
            ))}
          </ul>
        </section>

        {notice ? <p className="note ok" role="status">{notice}</p> : null}
        {err ? <p className="note bad" role="alert">{err}</p> : null}

        <button type="button" className="btn wide" onClick={onClose}>Done</button>
      </div>
    </dialog>
  )
}
