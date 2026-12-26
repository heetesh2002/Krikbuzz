import { useRef, useState } from 'react'
import { ApiError, api } from '../api'
import { IconMic, IconSend } from './icons'

const IDEAS = ['Who is the top scorer?', 'How many sixes so far?', "What's the run rate?", 'Who has taken the most wickets?', 'What happened in the last over?']

export default function Ask({ matchId }) {
  const [q, setQ] = useState('')
  const [log, setLog] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [listening, setListening] = useState(false)
  const rec = useRef(null)
  const Speech = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)

  async function ask(question) {
    const text = (question ?? q).trim()
    if (text.length < 2 || busy) return
    setBusy(true); setErr('')
    try {
      const r = await api.ask(matchId, text)
      setLog((l) => [{ q: text, ...r, id: Date.now() }, ...l])
      setQ('')
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 429 ? 'You are asking very quickly. Try again in a minute.' : e.message)
    } finally { setBusy(false) }
  }

  function listen() {
    if (!Speech) return
    if (listening) { rec.current?.stop(); return }
    const r = new Speech()
    r.lang = 'en-IN'; r.interimResults = false
    r.onresult = (e) => { const t = e.results[0][0].transcript; setQ(t); ask(t) }
    r.onend = () => setListening(false)
    r.onerror = () => setListening(false)
    rec.current = r; setListening(true); r.start()
  }

  return (
    <div className="ask">
      <h2>Ask the match</h2>
      <p className="lede">Answers come only from this match's recorded deliveries. If the data can't answer, you'll be told.</p>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); ask() }}>
        <label className="sr" htmlFor="ask-input">Your question</label>
        <input id="ask-input" value={q} maxLength={300} autoComplete="off" placeholder="Who is the top scorer?" onChange={(e) => setQ(e.target.value)} />
        {Speech ? <button type="button" className={`btn icon${listening ? ' rec' : ''}`} onClick={listen} aria-pressed={listening} aria-label={listening ? 'Stop listening' : 'Ask by voice'}><IconMic /></button> : null}
        <button className="btn primary icon" disabled={busy || q.trim().length < 2} aria-label="Ask"><IconSend /></button>
      </form>
      <div className="ideas">{IDEAS.map((i) => (<button key={i} className="idea" onClick={() => ask(i)} disabled={busy}>{i}</button>))}</div>
      {err ? <p className="note bad" role="alert">{err}</p> : null}
      {busy ? <p className="muted" role="status">Checking the scorebook</p> : null}
      <ul className="answers" aria-live="polite">
        {log.length === 0 && !busy ? <li className="empty-inline">Pick a question above or type your own.</li> : null}
        {log.map((a) => (
          <li key={a.id} className={a.grounded ? '' : 'refused'}>
            <p className="aq">{a.q}</p>
            <p className="aa">{a.answer}</p>
            <small>{a.grounded ? 'From the match data' : 'Not in the match data'}</small>
          </li>
        ))}
      </ul>
    </div>
  )
}
