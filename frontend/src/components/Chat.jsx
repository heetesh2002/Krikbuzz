import { useEffect, useRef, useState } from 'react'
import { ApiError, api } from '../api'
import { IconSend } from './icons'

export default function Chat({ matchId, chat, user, onLogin, chatEnabled = true }) {
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const list = useRef(null)
  const stick = useRef(true)

  useEffect(() => {
    const el = list.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [chat])

  async function send(e) {
    e.preventDefault()
    const t = text.trim()
    if (!t || busy) return
    setBusy(true); setErr('')
    try {
      await api.sendChat(matchId, t)
      setText('')
    } catch (ex) {
      if (ex instanceof ApiError && ex.status === 429) setErr(`Slow down: you can send 5 messages every 10 seconds. Try again in ${ex.retryAfter || 5}s.`)
      else if (ex instanceof ApiError && ex.status === 422) setErr('That message was blocked. Keep the chat respectful and try again.')
      else if (ex instanceof ApiError && ex.status === 401) { setErr('Your session expired. Log in again.'); onLogin() }
      else setErr(ex.message)
    } finally { setBusy(false) }
  }

  return (
    <div className="chat">
      <h2>Fan chat</h2>
      <div className="msgs" ref={list} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60 }}
        role="log" aria-live="polite" aria-label="Chat messages" tabIndex={0}>
        {chat.length === 0 ? <p className="empty-inline">No messages yet. Say something about the over.</p> : null}
        {chat.map((m) => (
          <p key={m.id} className={`msg${user && m.user_id === user.id ? ' mine' : ''}`}>
            <b>{m.name}</b> <span>{m.text}</span>
          </p>
        ))}
      </div>
      {!chatEnabled ? (
        <p className="note bad" role="status">Fan chat is currently disabled by an admin.</p>
      ) : user ? (
        <form onSubmit={send} className="composer">
          <label className="sr" htmlFor="chat-input">Message</label>
          <input id="chat-input" value={text} maxLength={300} autoComplete="off" placeholder="Message the other fans" onChange={(e) => setText(e.target.value)} />
          <button className="btn primary icon" disabled={busy || !text.trim()} aria-label="Send message"><IconSend /></button>
        </form>
      ) : (
        <button className="btn primary wide" onClick={onLogin}>Log in to join the chat</button>
      )}
      {err ? <p className="note bad" role="alert">{err}</p> : null}
    </div>
  )
}
