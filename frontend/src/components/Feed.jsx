import { Chip } from './Scoreboard'

function groupByOver(balls) {
  const groups = []
  for (let i = balls.length - 1; i >= 0; i--) {
    const b = balls[i]
    const g = groups[groups.length - 1]
    if (g && g.game === b.game && g.innings === b.innings && g.over === b.over) g.balls.push(b)
    else groups.push({ game: b.game, innings: b.innings, over: b.over, team: b.batting_team, balls: [b] })
  }
  return groups // newest over first, newest ball first inside it
}

function SummaryCard({ s }) {
  return (
    <li className="summary">
      <h3>{s.batting_team} innings summary</h3>
      <p className="sum-head">{s.headline}</p>
      <ul>{s.highlights.map((h, i) => (<li key={i}>{h}</li>))}</ul>
    </li>
  )
}

export default function Feed({ balls, summaries, loading, conn }) {
  if (loading) {
    return (
      <section className="feed" aria-busy="true" aria-label="Loading commentary">
        {[0, 1, 2, 3].map((i) => (<div key={i} className="sk sk-row" />))}
      </section>
    )
  }
  if (!balls.length) {
    return (
      <section className="feed empty">
        <h2>Commentary</h2>
        <p>No deliveries yet. Commentary appears here ball by ball once play starts.</p>
      </section>
    )
  }
  const groups = groupByOver(balls)
  return (
    <section className="feed" aria-label="Ball-by-ball commentary">
      <div className="feed-head">
        <h2>Commentary</h2>
        {conn !== 'live' ? <span className="pill warn">Catching up</span> : null}
      </div>
      <ol className="groups">
        {groups.flatMap((g) => {
          const key = `${g.game}-${g.innings}-${g.over}`
          const runs = g.balls.reduce((n, b) => n + b.runs, 0)
          const wk = g.balls.filter((b) => b.wicket).length
          const sum = g.balls[0].innings_end ? summaries[`${g.game}-${g.innings}`] : null
          const items = []
          if (sum) items.push(<SummaryCard key={`s${key}`} s={sum} />)
          items.push(
            <li key={key} className="group">
              <div className="group-head">
                <h3>Over {g.over + 1}</h3>
                <span>{runs} {runs === 1 ? 'run' : 'runs'}{wk ? `, ${wk} ${wk === 1 ? 'wicket' : 'wickets'}` : ''}</span>
              </div>
              <ol className="rows">
                {g.balls.map((b) => (
                  <li key={b.seq} className={`row k-${b.wicket ? 'wicket' : b.batter_runs >= 4 ? 'boundary' : 'plain'}`}>
                    <span className="ov">{b.over}.{b.ball}</span>
                    <Chip ball={b} small />
                    <p>{b.commentary || <span className="typing" aria-label="Commentary on its way">Writing commentary</span>}</p>
                  </li>
                ))}
              </ol>
            </li>,
          )
          return items
        })}
      </ol>
    </section>
  )
}
