import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, wsUrl } from './api'
import { derive } from './lib/cricket'

const MAX_BALLS = 220
const REACTION_EMOJIS = ['🔥', '👏', '🏏', '😱', '🎉']
const EMPTY_REACTIONS = Object.fromEntries(REACTION_EMOJIS.map((e) => [e, 0]))
const cacheKey = (id) => `kb:last:${id}`

/** One match, live: loads the scoreboard, follows the WebSocket, and replays anything missed after a drop. */
export function useMatch(matchId) {
  const [phase, setPhase] = useState('loading') // loading | ready | error
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(false) // showing a saved scoreboard
  const [match, setMatch] = useState(null)
  const [balls, setBalls] = useState([])
  const [summaries, setSummaries] = useState({})
  const [chat, setChat] = useState([])
  const [board, setBoard] = useState([])
  const [overResult, setOverResult] = useState(null)
  const [reactions, setReactions] = useState({ counts: EMPTY_REACTIONS, bursts: [] })
  const [siteSettings, setSiteSettings] = useState({ chat_enabled: true, predictions_enabled: true })
  const [conn, setConn] = useState('connecting') // connecting | live | reconnecting
  const lastSeq = useRef(0)
  const lastMsg = useRef(Date.now())
  const seenReactions = useRef(new Set())

  const refreshBoard = useCallback(() => api.leaderboard(matchId).then((r) => setBoard(r.leaderboard)).catch(() => {}), [matchId])

  const load = useCallback(async () => {
    try {
      const st = await api.state(matchId)
      setMatch(st.match)
      setBalls(st.balls)
      lastSeq.current = st.last_seq
      setOffline(false)
      setPhase('ready')
      setError('')
      try { localStorage.setItem(cacheKey(matchId), JSON.stringify({ match: st.match, balls: st.balls.slice(-80), seq: st.last_seq })) } catch {}
      api.summaries(matchId).then((r) => setSummaries(Object.fromEntries(r.summaries.map((s) => [`${s.game}-${s.innings}`, s])))).catch(() => {})
      api.chatHistory(matchId).then((r) => setChat(r.messages)).catch(() => {})
      api.settings().then((r) => setSiteSettings({ chat_enabled: r.chat_enabled !== false, predictions_enabled: r.predictions_enabled !== false })).catch(() => {})
      refreshBoard()
      return true
    } catch (e) {
      let saved = null
      try { saved = JSON.parse(localStorage.getItem(cacheKey(matchId))) } catch {}
      if (saved) {
        setMatch(saved.match); setBalls(saved.balls); lastSeq.current = saved.seq
        setOffline(true); setPhase('ready')
      } else {
        setError(e.message); setPhase('error')
      }
      return false
    }
  }, [matchId, refreshBoard])

  useEffect(() => {
    let ws, retry, watchdog, closed = false, attempts = 0

    const handle = (m) => {
      lastMsg.current = Date.now()
      switch (m.type) {
        case 'ball':
          if (m.seq <= lastSeq.current) return
          lastSeq.current = m.seq
          setBalls((prev) => [...prev, m].slice(-MAX_BALLS))
          break
        case 'commentary':
          setBalls((prev) => prev.map((b) => (b.seq === m.ball_seq ? { ...b, commentary: m.text } : b)))
          break
        case 'chat':
          setChat((prev) => (prev.some((x) => x.id === m.id) ? prev : [...prev, m].slice(-150)))
          break
        case 'summary':
          setSummaries((prev) => ({ ...prev, [`${m.game}-${m.innings}`]: m }))
          break
        case 'over_result':
          setOverResult(m)
          refreshBoard()
          break
        case 'reaction':
          if (!m.emoji || seenReactions.current.has(m.id)) break
          seenReactions.current.add(m.id)
          setReactions((prev) => ({
            counts: { ...prev.counts, [m.emoji]: (prev.counts[m.emoji] || 0) + 1 },
            bursts: [...prev.bursts.slice(-5), { id: m.id, emoji: m.emoji, name: m.name || 'Fan' }],
          }))
          break
        case 'leaderboard':
          break
        case 'settings':
          setSiteSettings({ chat_enabled: m.chat_enabled !== false, predictions_enabled: m.predictions_enabled !== false })
          break
        default:
      }
    }

    const connect = () => {
      if (closed) return
      setConn(attempts ? 'reconnecting' : 'connecting')
      ws = new WebSocket(wsUrl(matchId, lastSeq.current)) // ask for everything after our last seq
      ws.onopen = () => { attempts = 0; setConn('live'); lastMsg.current = Date.now() }
      ws.onmessage = (e) => { try { handle(JSON.parse(e.data)) } catch {} }
      ws.onclose = () => {
        clearInterval(watchdog)
        if (closed) return
        setConn('reconnecting')
        attempts += 1
        retry = setTimeout(async () => {
          // away for a long time: reload the scoreboard instead of replaying a huge backlog
          if (Date.now() - lastMsg.current > 120000) await load()
          connect()
        }, Math.min(500 * 2 ** (attempts - 1), 8000))
      }
      ws.onerror = () => ws.close()
      watchdog = setInterval(() => {
        if (ws.readyState === 1) ws.send('ping')
        if (Date.now() - lastMsg.current > 15000 && ws.readyState === 1) ws.close() // silent socket: reconnect
      }, 6000)
    }

    const wake = () => {
      if (document.visibilityState === 'visible' && ws && ws.readyState > 1) { clearTimeout(retry); connect() }
    }
    document.addEventListener('visibilitychange', wake)
    window.addEventListener('online', wake)

    setPhase('loading')
    setReactions({ counts: EMPTY_REACTIONS, bursts: [] })
    seenReactions.current.clear()
    load().then(() => connect())
    return () => {
      closed = true
      clearTimeout(retry); clearInterval(watchdog)
      document.removeEventListener('visibilitychange', wake)
      window.removeEventListener('online', wake)
      if (ws) { ws.onclose = null; ws.close() }
    }
  }, [matchId, load, refreshBoard])

  const sendReaction = useCallback(async (emoji) => {
    const m = await api.react(matchId, emoji)
    if (!seenReactions.current.has(m.id)) {
      seenReactions.current.add(m.id)
      setReactions((prev) => ({
        counts: { ...prev.counts, [m.emoji]: (prev.counts[m.emoji] || 0) + 1 },
        bursts: [...prev.bursts.slice(-5), { id: m.id, emoji: m.emoji, name: m.name || 'Fan' }],
      }))
    }
    return m
  }, [matchId])

  const view = useMemo(() => derive(balls, match), [balls, match])
  return { phase, error, offline, match, balls, view, summaries, chat, board, overResult, reactions, sendReaction, siteSettings, setSiteSettings, conn, reload: load, refreshBoard }
}
