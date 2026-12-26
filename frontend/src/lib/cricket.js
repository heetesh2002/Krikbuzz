// Client-side cricket maths. Mirrors backend/app/scorecard.py so the scorecard can be rebuilt offline.

export const oversStr = (legal) => `${Math.floor(legal / 6)}.${legal % 6}`

export function ballLabel(b) {
  if (b.wicket) return 'W'
  if (b.extra_type === 'wide') return b.extras === 1 ? 'Wd' : `Wd${b.extras}`
  if (b.extra_type === 'noball') return b.batter_runs ? `Nb${b.batter_runs}` : 'Nb'
  if (b.extra_type === 'bye') return `B${b.extras}`
  if (b.extra_type === 'legbye') return `Lb${b.extras}`
  return String(b.batter_runs)
}

export function ballKind(b) {
  if (b.wicket) return 'wicket'
  if (b.extra_type) return 'extra'
  return { 0: 'dot', 4: 'four', 6: 'six' }[b.batter_runs] || 'run'
}

export function inningsStats(balls) {
  const bat = new Map()
  const bowl = new Map()
  const fow = []
  let runs = 0, wickets = 0, legal = 0, extras = 0
  const ensure = (n) => {
    if (!bat.has(n)) bat.set(n, { name: n, runs: 0, balls: 0, fours: 0, sixes: 0, out: null })
    return bat.get(n)
  }
  for (const b of balls) {
    runs += b.runs
    legal += b.legal ? 1 : 0
    extras += b.extras
    const s = ensure(b.batter)
    s.runs += b.batter_runs
    if (b.extra_type !== 'wide') s.balls += 1
    if (b.batter_runs === 4) s.fours += 1
    if (b.batter_runs === 6) s.sixes += 1
    if (!bowl.has(b.bowler)) bowl.set(b.bowler, { name: b.bowler, legal: 0, runs: 0, wickets: 0 })
    const w = bowl.get(b.bowler)
    w.legal += b.legal ? 1 : 0
    w.runs += b.batter_runs + (b.extra_type === 'wide' || b.extra_type === 'noball' ? b.extras : 0)
    if (b.wicket) {
      wickets += 1
      const who = b.dismissed || b.batter
      ensure(who).out = b.wicket_kind === 'run out' ? 'run out' : `${b.wicket_kind} b ${b.bowler}`
      if (b.wicket_kind !== 'run out') w.wickets += 1
      fow.push({ wicket: wickets, runs, batter: who, over: oversStr(legal) })
    }
  }
  return { runs, wickets, legal, extras, batters: [...bat.values()], bowlers: [...bowl.values()], fow }
}

// Everything the scoreboard needs, derived from the balls we hold (works offline too).
export function derive(balls, match) {
  const last = balls[balls.length - 1]
  if (!last) return null
  const inn = balls.filter((b) => b.game === last.game && b.innings === last.innings)
  const first = balls.filter((b) => b.game === last.game && b.innings === 1)
  const st = inningsStats(inn)
  const overs = match?.overs ?? 10
  const target = last.innings === 2 && first.length ? first[first.length - 1].score.runs + 1 : null
  const ballsLeft = overs * 6 - last.score.legal_balls
  const need = target ? Math.max(target - last.score.runs, 0) : null
  const thisOver = inn.filter((b) => b.over === last.over)
  const crease = last.innings_end ? [] : st.batters.filter((b) => !b.out).slice(-2)
  const innings = [1, 2]
    .map((i) => {
      const bs = balls.filter((b) => b.game === last.game && b.innings === i)
      if (!bs.length) return null
      const l = bs[bs.length - 1]
      return { innings: i, team: l.batting_team, runs: l.score.runs, wickets: l.score.wickets, overs: l.score.overs, done: l.innings_end }
    })
    .filter(Boolean)
  // the first over that has not started yet: where predictions are open
  let open = null
  if (last.innings_end) open = last.innings === 1 ? { game: last.game, innings: 2, over: 0 } : { game: last.game + 1, innings: 1, over: 0 }
  else if (last.over + 1 < overs) open = { game: last.game, innings: last.innings, over: last.over + 1 }
  const strikerName = last.innings_end || last.wicket ? null : last.batter
  return {
    last, st, target, need, ballsLeft,
    required: target && ballsLeft > 0 ? +((need * 6) / ballsLeft).toFixed(2) : null,
    thisOver, crease, strikerName, innings, open,
    ballsLeftInOver: 6 - (last.ball === 6 ? 0 : last.ball),
    bowler: last.bowler,
    score: last.score, team: last.batting_team, inningsNo: last.innings, game: last.game,
  }
}

export function winProbability(view, match) {
  if (!view || !view.target) return null
  const overs = match?.overs ?? 10
  const bowlingTeam = match?.team_a === view.team ? match.team_b : (match?.team_a || 'Opposition')
  const { need, ballsLeft, score, target } = view
  if (need === 0) {
    return { battingTeam: view.team, bowlingTeam, battingPct: 100, bowlingPct: 0 }
  }
  if (ballsLeft <= 0 || score.wickets >= 10) {
    return { battingTeam: view.team, bowlingTeam, battingPct: 0, bowlingPct: 100 }
  }
  const parRate = Math.max(6, (target - 1) / overs)
  const wicketsFactor = 0.45 + 0.55 * ((10 - score.wickets) / 10)
  const expectedRemaining = (parRate / 6) * wicketsFactor * ballsLeft
  const scale = Math.max(6, Math.sqrt(ballsLeft) * 2.2)
  const margin = (expectedRemaining - need) / scale
  const battingPct = Math.round(Math.min(98, Math.max(2, 100 / (1 + Math.exp(-margin)))))
  return { battingTeam: view.team, bowlingTeam, battingPct, bowlingPct: 100 - battingPct }
}

export function formatShareSummary(view, match) {
  if (!view) return `${match?.title || 'Krikbuzz Live'} — Live cricket match centre`
  const { team, score, target, need, ballsLeft, crease } = view
  const line1 = `${match?.title || team}: ${team} ${score.runs}/${score.wickets} (${score.overs} ov, RR ${score.run_rate.toFixed(2)})`
  const line2 = target
    ? (need > 0 && ballsLeft > 0 ? `Need ${need} runs from ${ballsLeft} balls (Target ${target})` : need === 0 ? `${team} chased down ${target}` : `Target was ${target}`)
    : '1st innings in progress'
  const topBat = crease[0] ? `At crease: ${crease.map((b) => `${b.name} ${b.runs}(${b.balls})`).join(', ')}` : ''
  const url = typeof window !== 'undefined' ? window.location.href : ''
  return [line1, line2, topBat, url].filter(Boolean).join('\n')
}
