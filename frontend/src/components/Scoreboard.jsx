import { useState } from 'react'
import { ballKind, ballLabel, formatShareSummary, winProbability } from '../lib/cricket'
import { IconShare } from './icons'
import Snowfall from './Snowfall'

const REACTION_LIST = ['🔥', '👏', '🏏', '😱', '🎉']

const KIND_NAME = { dot: 'dot ball', run: 'runs', four: 'four', six: 'six', wicket: 'wicket', extra: 'extra' }

export function Chip({ ball, small }) {
  const kind = ballKind(ball)
  return (
    <span className={`chip k-${kind}${small ? ' sm' : ''}`} role="img" aria-label={`${ballLabel(ball)}, ${KIND_NAME[kind]}`}>
      {ballLabel(ball)}
    </span>
  )
}

function OverStrip({ view }) {
  const legal = view.thisOver.filter((b) => b.legal).length
  const pad = Math.max(0, 6 - legal)
  return (
    <div className="over" aria-label={`Over ${view.last.over + 1}`}>
      <span className="over-name">Over {view.last.over + 1}</span>
      <ol className="over-chips">
        {view.thisOver.map((b) => (<li key={b.seq}><Chip ball={b} /></li>))}
        {Array.from({ length: pad }, (_, i) => (<li key={`e${i}`}><span className="chip k-empty" aria-hidden="true" /></li>))}
      </ol>
    </div>
  )
}

const MOMENT = { four: 'Four', six: 'Six', wicket: 'Wicket' }

// runs and wickets for each over of one innings; overs we only partly hold are left out
function overTotals(balls, game, innings) {
  const out = []
  for (const b of balls) {
    if (b.game !== game || b.innings !== innings) continue
    if (!out[b.over]) {
      if (b.score.legal_balls !== b.over * 6 + (b.legal ? 1 : 0)) continue
      out[b.over] = { runs: 0, wickets: 0 }
    }
    out[b.over].runs += b.runs
    out[b.over].wickets += b.wicket ? 1 : 0
  }
  return out
}

// "Manhattan" chart: one bar per over, with the first innings behind it during a chase
function Manhattan({ balls, game, inningsNo, overs }) {
  const now = overTotals(balls, game, inningsNo)
  const before = inningsNo === 2 ? overTotals(balls, game, 1) : []
  const max = Math.max(12, ...[...now, ...before].map((o) => o?.runs ?? 0))
  const height = (o) => ({ height: `${(o.runs / max) * 100}%` })
  return (
    <figure className="manhattan">
      <figcaption>Runs per over{before.length ? <span><i className="key-before" />First innings</span> : null}</figcaption>
      <ol style={{ gridTemplateColumns: `repeat(${overs}, 1fr)` }}>
        {Array.from({ length: overs }, (_, i) => (
          <li key={i}>
            <span className="sr">{now[i] ? `Over ${i + 1}: ${now[i].runs} runs, ${now[i].wickets} wickets` : `Over ${i + 1}: no data`}</span>
            <div className="plot" aria-hidden="true">
              {before[i] ? <span className="bar before" style={height(before[i])} /> : null}
              {now[i] ? (
                <span className="bar" style={height(now[i])}>
                  <b>{now[i].runs}</b>
                  {now[i].wickets ? <span className="fell">{Array.from({ length: now[i].wickets }, (_, k) => <i key={k} />)}</span> : null}
                </span>
              ) : null}
            </div>
            <small aria-hidden="true">{i + 1}</small>
          </li>
        ))}
      </ol>
    </figure>
  )
}

function Skeleton() {
  return (
    <section className="hero" aria-busy="true" aria-label="Loading scoreboard">
      <div className="sk sk-line" style={{ width: '40%' }} />
      <div className="sk sk-score" />
      <div className="sk sk-line" style={{ width: '60%' }} />
      <div className="sk sk-chips" />
    </section>
  )
}

export default function Scoreboard({ view, match, balls, loading, reactions, onReact }) {
  const [copied, setCopied] = useState(false)
  if (loading) return <Skeleton />
  if (!view) {
    return (
      <section className="hero hero-empty" aria-label="Scoreboard">
        <Snowfall variant="hero" />
        <h2 className="hero-title">{match?.title}</h2>
        <p>This match hasn't started. The first ball will appear here as soon as it is bowled.</p>
      </section>
    )
  }
  const { score, st, target, need, ballsLeft, required, crease, strikerName, innings, inningsNo, game } = view
  const prev = innings.find((i) => i.innings === 1 && inningsNo === 2)
  const bowl = st.bowlers.find((b) => b.name === view.bowler)
  const bowlOvers = bowl ? `${Math.floor(bowl.legal / 6)}.${bowl.legal % 6}` : null
  const winProb = winProbability(view, match)

  async function shareScore() {
    const text = formatShareSummary(view, match)
    try {
      if (navigator.share) {
        await navigator.share({ title: `${match?.title || 'Krikbuzz Live'}`, text, url: window.location.href })
        return
      }
    } catch {}
    try {
      await navigator.clipboard?.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {}
  }

  return (
    <section className="hero" aria-label="Scoreboard">
      <Snowfall variant="hero" />
      {MOMENT[ballKind(view.last)] ? (
        <span key={view.last.seq} className={`moment m-${ballKind(view.last)}`} aria-hidden="true">{MOMENT[ballKind(view.last)]}</span>
      ) : null}
      <div className="hero-top">
        <h2 className="hero-team">{view.team} batting</h2>
        <div className="hero-meta">
          <span className="hero-inn">Innings {inningsNo} of game {game}</span>
          <button type="button" className="hero-share" onClick={shareScore} aria-label="Share match score">
            <IconShare /><span>{copied ? 'Copied!' : 'Share'}</span>
          </button>
        </div>
      </div>
      <div className="score" aria-label={`${score.runs} for ${score.wickets}`}>
        <span className="runs">{score.runs}</span>
        <span className="slash">/</span>
        <span className="wk">{score.wickets}</span>
      </div>
      <dl className="stats">
        <div><dt>Overs</dt><dd>{score.overs}</dd></div>
        <div><dt>Run rate</dt><dd>{score.run_rate.toFixed(2)}</dd></div>
        {target ? <div><dt>Target</dt><dd>{target}</dd></div> : null}
        {required != null ? <div><dt>Required</dt><dd>{required.toFixed(2)}</dd></div> : null}
      </dl>
      {target ? (
        <p className="chase">
          {need > 0 && ballsLeft > 0 ? `${view.team} need ${need} from ${ballsLeft} balls` : need === 0 ? `${view.team} have reached the target` : `${prev?.team ?? 'The opposition'} defended ${target - 1}`}
        </p>
      ) : prev ? null : (
        <p className="chase quiet">First innings in progress</p>
      )}
      {target ? (
        <div className="chase-bar" role="progressbar" aria-label="Runs towards target" aria-valuemin={0} aria-valuemax={target} aria-valuenow={Math.min(score.runs, target)}>
          <span style={{ width: `${Math.min(100, (score.runs / target) * 100)}%` }} />
        </div>
      ) : null}
      {winProb ? (
        <div className="win-prob" aria-label={`Win probability: ${winProb.battingTeam} ${winProb.battingPct} percent, ${winProb.bowlingTeam} ${winProb.bowlingPct} percent`}>
          <div className="win-prob-head">
            <span>{winProb.battingTeam} <b>{winProb.battingPct}%</b></span>
            <small>Win probability</small>
            <span><b>{winProb.bowlingPct}%</b> {winProb.bowlingTeam}</span>
          </div>
          <div className="win-prob-track" aria-hidden="true">
            <span className="win-prob-bat" style={{ width: `${winProb.battingPct}%` }} />
          </div>
        </div>
      ) : null}
      {prev ? <p className="prev">{prev.team} made {prev.runs}/{prev.wickets} in {prev.overs} overs</p> : null}
      <OverStrip view={view} />
      <div className="crease">
        <ul className="bats">
          {crease.length === 0 ? <li className="muted">Next batters coming in</li> : null}
          {crease.map((b) => (
            <li key={b.name}>
              <span className="bn">{b.name}{b.name === strikerName ? <abbr title="on strike" className="star">*</abbr> : null}</span>
              <span className="bs">{b.runs} <small>({b.balls})</small></span>
            </li>
          ))}
        </ul>
        {view.bowler ? (
          <p className="bowl"><span>Bowling</span> {view.bowler}{bowl ? <small> {bowl.wickets}/{bowl.runs} ({bowlOvers})</small> : null}</p>
        ) : null}
      </div>
      <Manhattan balls={balls} game={game} inningsNo={inningsNo} overs={match?.overs ?? 10} />
      {onReact ? (
        <div className="react-row">
          <div className="react-bar" role="group" aria-label="Live fan reactions">
            {REACTION_LIST.map((emoji) => (
              <button key={emoji} type="button" className="react-btn" title={`React with ${emoji}`} onClick={() => onReact(emoji).catch(() => {})} aria-label={`React with ${emoji}`}>
                <span>{emoji}</span>
                {reactions?.counts?.[emoji] ? <small>{reactions.counts[emoji]}</small> : null}
              </button>
            ))}
          </div>
          {reactions?.bursts?.length ? (
            <div className="react-bursts" aria-live="polite">
              {reactions.bursts.slice(-3).map((b) => (
                <span key={b.id} className="react-burst">{b.emoji} {b.name}</span>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}
