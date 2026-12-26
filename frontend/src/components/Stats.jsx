import { useEffect, useState } from 'react'
import { inningsStats, oversStr } from '../lib/cricket'

export default function Stats({ balls, match, view, loading }) {
  const [selectedInnings, setSelectedInnings] = useState(1)

  useEffect(() => {
    if (view?.inningsNo) setSelectedInnings(view.inningsNo)
  }, [view?.game, view?.inningsNo])

  if (loading) {
    return (
      <div className="stats-tab" aria-busy="true" aria-label="Loading match stats">
        <h2>Match stats</h2>
        <div className="sk sk-row" />
        <div className="sk sk-row" />
      </div>
    )
  }

  if (!view || !balls.length) {
    return (
      <div className="empty">
        <h2>Match stats</h2>
        <p>Full batting and bowling tables appear here once the first ball is bowled.</p>
      </div>
    )
  }

  const gameBalls = balls.filter((b) => b.game === view.game)
  const available = [1, 2].filter((inn) => gameBalls.some((b) => b.innings === inn))
  const innNo = available.includes(selectedInnings) ? selectedInnings : available[available.length - 1]
  const innBalls = gameBalls.filter((b) => b.innings === innNo)
  const st = inningsStats(innBalls)
  const last = innBalls[innBalls.length - 1]
  const team = last?.batting_team || (innNo === 1 ? match?.team_a : match?.team_b)
  const rr = st.legal ? ((st.runs * 6) / st.legal).toFixed(2) : '0.00'

  return (
    <div className="stats-tab">
      <div className="stats-head">
        <h2>Match scorecard</h2>
        {available.length > 1 ? (
          <div className="inn-switch" role="group" aria-label="Select innings">
            {available.map((i) => (
              <button
                key={i}
                type="button"
                className={`inn-btn${innNo === i ? ' on' : ''}`}
                aria-pressed={innNo === i}
                onClick={() => setSelectedInnings(i)}
              >
                {i === 1 ? '1st Inn' : '2nd Inn'}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <p className="stats-summary">
        <strong>{team}</strong>{' '}
        <span className="num">{st.runs}/{st.wickets}</span>{' '}
        <span className="muted">({oversStr(st.legal)} ov &bull; RR {rr} &bull; Extras {st.extras})</span>
      </p>

      <h3 className="sub">Batting</h3>
      <div className="table-wrap">
        <table className="card-table">
          <thead>
            <tr>
              <th>Batter</th>
              <th className="num">R</th>
              <th className="num">B</th>
              <th className="num">4s</th>
              <th className="num">6s</th>
              <th className="num">SR</th>
            </tr>
          </thead>
          <tbody>
            {st.batters.map((b) => {
              const sr = b.balls ? ((b.runs * 100) / b.balls).toFixed(1) : '0.0'
              return (
                <tr key={b.name} className={b.out ? '' : 'not-out'}>
                  <td>
                    <div className="pname">{b.name}{!b.out ? <em className="not-out-tag"> *</em> : null}</div>
                    <div className="pmeta">{b.out || 'not out'}</div>
                  </td>
                  <td className="num"><strong>{b.runs}</strong></td>
                  <td className="num">{b.balls}</td>
                  <td className="num">{b.fours}</td>
                  <td className="num">{b.sixes}</td>
                  <td className="num">{sr}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <h3 className="sub">Bowling</h3>
      <div className="table-wrap">
        <table className="card-table">
          <thead>
            <tr>
              <th>Bowler</th>
              <th className="num">O</th>
              <th className="num">R</th>
              <th className="num">W</th>
              <th className="num">Econ</th>
            </tr>
          </thead>
          <tbody>
            {st.bowlers.map((w) => {
              const econ = w.legal ? ((w.runs * 6) / w.legal).toFixed(2) : '0.00'
              return (
                <tr key={w.name}>
                  <td><span className="pname">{w.name}</span></td>
                  <td className="num">{oversStr(w.legal)}</td>
                  <td className="num">{w.runs}</td>
                  <td className="num"><strong>{w.wickets}</strong></td>
                  <td className="num">{econ}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {st.fow.length > 0 ? (
        <>
          <h3 className="sub">Fall of wickets</h3>
          <ol className="fow-list">
            {st.fow.map((f) => (
              <li key={`${f.wicket}-${f.over}`} className="fow-chip">
                <strong>{f.wicket}-{f.runs}</strong>{' '}
                <span>{f.batter}</span>{' '}
                <small className="muted">({f.over})</small>
              </li>
            ))}
          </ol>
        </>
      ) : null}
    </div>
  )
}
