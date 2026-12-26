import { useCallback, useEffect, useState } from 'react'
import { ApiError, api } from '../api'

const OPTIONS = [
  { bucket: '0-5', big: '0–5', title: '0 to 5 runs', hint: 'A quiet over' },
  { bucket: '6-10', big: '6–10', title: '6 to 10 runs', hint: 'A busy over' },
  { bucket: '11+', big: '11+', title: '11 or more', hint: 'A big over' },
]

export default function Predict({ matchId, view, user, onLogin, overResult, predictionsEnabled = true }) {
  const [mine, setMine] = useState([])
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const open = view?.open
  const refresh = useCallback(() => (user ? api.myPredictions(matchId).then((r) => setMine(r.predictions)).catch(() => {}) : setMine([])), [matchId, user])
  useEffect(() => { refresh() }, [refresh, overResult])
  useEffect(() => { setMsg(null) }, [open?.over, open?.innings])

  const chosen = open && mine.find((p) => p.innings === open.innings && p.over === open.over && p.points === null)

  async function pick(bucket) {
    if (!user) return onLogin()
    setBusy(true); setMsg(null)
    try {
      await api.predict(matchId, { innings: open.innings, over: open.over, bucket })
      setMsg({ ok: true, text: `Locked in for over ${open.over + 1}. You'll see the result when the over ends.` })
      await refresh()
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError && e.status === 409 ? "That over has just started, so it's locked. Predict the next one." : e.message })
    } finally { setBusy(false) }
  }

  if (!view) return <div className="empty"><h2>Predictions</h2><p>Predictions open once the first ball is bowled.</p></div>
  if (!open) return <div className="empty"><h2>Predictions</h2><p>That was the last over of the innings. Predictions reopen when the next innings starts.</p></div>

  return (
    <div className="predict">
      <h2>Predict over {open.over + 1}</h2>
      <p className="lede">How many runs will come in this over? Wides and no-balls count.</p>
      <div className="lock-note">
        <span className="lock-dot" aria-hidden="true" />
        {view.ballsLeftInOver > 0 && view.ballsLeftInOver < 7 && !view.last.innings_end
          ? `Locks at the first ball of the over. ${view.ballsLeftInOver} ${view.ballsLeftInOver === 1 ? 'ball' : 'balls'} left in the current one.`
          : 'Locks at the first ball of the over.'}
      </div>
      <div className="options" role="radiogroup" aria-label="Runs in the next over">
        {OPTIONS.map((o) => (
          <button key={o.bucket} role="radio" aria-checked={chosen?.bucket === o.bucket} className={`opt${chosen?.bucket === o.bucket ? ' on' : ''}`}
            disabled={busy || !!chosen || !predictionsEnabled} onClick={() => pick(o.bucket)}>
            <b aria-hidden="true">{o.big}</b>
            <strong>{o.title}</strong>
            <span>{o.hint}</span>
          </button>
        ))}
      </div>
      {!predictionsEnabled ? <p className="note bad" role="status">Predictions are currently disabled by an admin.</p> : null}
      {!user && predictionsEnabled ? <button className="btn primary wide" onClick={onLogin}>Log in to predict</button> : null}
      {chosen ? <p className="note ok" role="status">You picked {chosen.bucket} for over {open.over + 1}. One prediction per over.</p> : null}
      {msg ? <p className={`note ${msg.ok ? 'ok' : 'bad'}`} role={msg.ok ? 'status' : 'alert'}>{msg.text}</p> : null}
      <p className="fine">10 points for the right range, 3 for the neighbouring one.</p>

      <h3 className="sub">Your recent overs</h3>
      {mine.filter((p) => p.points !== null).length === 0 ? (
        <p className="muted">{user ? 'Scored predictions show up here after each over.' : 'Log in to see your results.'}</p>
      ) : (
        <ul className="hist">
          {mine.filter((p) => p.points !== null).map((p) => (
            <li key={`${p.game}-${p.innings}-${p.over}`}>
              <span>Over {p.over + 1}</span>
              <span>Picked {p.bucket}, got {p.over_runs}</span>
              <b className={p.points ? 'plus' : ''}>+{p.points}</b>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
