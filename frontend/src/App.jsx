import { useEffect, useMemo, useRef, useState } from 'react'
import { api, getToken, setToken } from './api'
import { useMatch } from './useMatch'
import { ballKind, ballLabel } from './lib/cricket'
import Scoreboard from './components/Scoreboard'
import Feed from './components/Feed'
import Predict from './components/Predict'
import Table from './components/Table'
import Chat from './components/Chat'
import Ask from './components/Ask'
import Stats from './components/Stats'
import AuthDialog from './components/AuthDialog'
import ProfileDialog from './components/ProfileDialog'
import SettingsDialog from './components/SettingsDialog'
import Snowfall from './components/Snowfall'
import { IconChat, IconChevronDown, IconFeed, IconLogout, IconMoon, IconSettings, IconSnow, IconSpark, IconStats, IconSun, IconTarget, IconTrophy, IconUser, KrikbuzzLogo } from './components/icons'

function useMedia(q) {
  const get = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(q).matches : false)
  const [m, setM] = useState(get)
  useEffect(() => {
    if (!window.matchMedia) return
    const mq = window.matchMedia(q)
    const on = () => setM(mq.matches)
    mq.addEventListener?.('change', on)
    return () => mq.removeEventListener?.('change', on)
  }, [q])
  return m
}

function useThemeMode() {
  const [theme, setTheme] = useState(() => {
    try {
      const saved = typeof localStorage !== 'undefined' ? localStorage.getItem('kb:theme') : null
      if (saved === 'light' || saved === 'dark') return saved
    } catch {}
    return typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  })

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    const meta = document.querySelector('meta[name="theme-color"]')
    if (meta) meta.setAttribute('content', theme === 'dark' ? '#070b14' : '#0d1b38')
    try { localStorage.setItem('kb:theme', theme) } catch {}
  }, [theme])

  return [theme, setTheme]
}

const TABS = [
  { id: 'feed', label: 'Feed', Icon: IconFeed, narrowOnly: true },
  { id: 'predict', label: 'Predict', Icon: IconTarget },
  { id: 'stats', label: 'Stats', Icon: IconStats },
  { id: 'table', label: 'Table', Icon: IconTrophy },
  { id: 'chat', label: 'Chat', Icon: IconChat },
  { id: 'ask', label: 'Ask', Icon: IconSpark },
]

export default function App() {
  const [matchId, setMatchId] = useState('demo')
  const [matches, setMatches] = useState([])
  const [user, setUser] = useState(null)
  const [authOpen, setAuthOpen] = useState(false)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [profileEditOpen, setProfileEditOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const profileRef = useRef(null)
  const [tab, setTab] = useState('feed')
  const [theme, setTheme] = useThemeMode()
  const wide = useMedia('(min-width: 980px)')
  const m = useMatch(matchId)
  const active = wide && tab === 'feed' ? 'predict' : tab

  useEffect(() => { api.matches().then((r) => setMatches(r.matches)).catch(() => {}) }, [])
  useEffect(() => {
    if (getToken()) api.me().then((r) => setUser(r.user)).catch(() => setToken(null))
  }, [])

  // screen readers hear wickets, boundaries and the end of an innings, not every dot ball
  const announce = useMemo(() => {
    const b = m.view?.last
    if (!b) return ''
    const k = ballKind(b)
    if (b.wicket) return `Wicket. ${b.dismissed || b.batter} is out. ${b.score.runs} for ${b.score.wickets}.`
    if (k === 'four' || k === 'six') return `${k === 'four' ? 'Four' : 'Six'} by ${b.batter}. ${b.score.runs} for ${b.score.wickets}.`
    if (b.innings_end) return `Innings over. ${b.batting_team} finished on ${b.score.runs} for ${b.score.wickets}.`
    return ''
  }, [m.view?.last?.seq])

  const loading = m.phase === 'loading'
  const logout = () => { setProfileMenuOpen(false); setToken(null); setUser(null) }

  useEffect(() => {
    if (!profileMenuOpen) return
    const onDown = (e) => {
      if (profileRef.current && !profileRef.current.contains(e.target)) setProfileMenuOpen(false)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') setProfileMenuOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [profileMenuOpen])

  const tabs = (
    <nav className="tabs" role="tablist" aria-label="Match sections">
      {TABS.map(({ id, label, Icon, narrowOnly }) => (
        <button key={id} role="tab" aria-selected={active === id} id={`tab-${id}`} aria-controls="panel"
          className={`tab${narrowOnly ? ' only-narrow' : ''}${active === id ? ' on' : ''}`} onClick={() => setTab(id)}>
          <Icon /><span>{label}</span>
        </button>
      ))}
    </nav>
  )

  const panel = (
    <div id="panel" role="tabpanel" aria-labelledby={`tab-${active}`} className="panel-body">
      {active === 'predict' && <Predict matchId={matchId} view={m.view} user={user} onLogin={() => setAuthOpen(true)} overResult={m.overResult} predictionsEnabled={m.siteSettings.predictions_enabled} />}
      {active === 'stats' && <Stats balls={m.balls} match={m.match} view={m.view} loading={loading} />}
      {active === 'table' && <Table board={m.board} user={user} loading={loading} />}
      {active === 'chat' && <Chat matchId={matchId} chat={m.chat} user={user} onLogin={() => setAuthOpen(true)} chatEnabled={m.siteSettings.chat_enabled} />}
      {active === 'ask' && <Ask matchId={matchId} />}
    </div>
  )

  return (
    <div className="app">
      <Snowfall variant="page" />
      <a className="skip" href="#main">Skip to the scoreboard</a>
      <header className="top-banner">
        <div className="top-banner-bg" aria-hidden="true">
          <Snowfall variant="banner" />
        </div>
        <div className="top-banner-inner">
          <div className="brand">
            <KrikbuzzLogo />
            <div className="brand-copy">
              <div className="brand-title">
                <span className="brand-name">Krik<span className="brand-buzz">buzz</span></span>
                <span className="brand-live">Live</span>
                <span className="brand-season" title="Winter Edition"><IconSnow /><span>Winter</span></span>
              </div>
              <span className="brand-sub">Ball-by-ball &bull; AI Match Centre</span>
            </div>
          </div>
          <div className="top-actions">
            <span className={`conn c-${m.conn}`} role="status">
              <i aria-hidden="true" />{m.conn === 'live' ? 'Live' : m.conn === 'connecting' ? 'Connecting' : 'Reconnecting'}
            </span>
            <div className="mode-switch" role="group" aria-label="Color mode">
              <button type="button" className={`mode-btn${theme === 'light' ? ' on' : ''}`} aria-pressed={theme === 'light'}
                aria-label="White mode" title="White mode" onClick={() => setTheme('light')}>
                <IconSun /><span>White</span>
              </button>
              <button type="button" className={`mode-btn${theme === 'dark' ? ' on' : ''}`} aria-pressed={theme === 'dark'}
                aria-label="Dark mode" title="Dark mode" onClick={() => setTheme('dark')}>
                <IconMoon /><span>Dark</span>
              </button>
            </div>
            {user ? (
              <div className="profile-wrap" ref={profileRef}>
                <button
                  type="button"
                  className="btn ghost profile-btn"
                  aria-haspopup="menu"
                  aria-expanded={profileMenuOpen}
                  aria-label="Profile menu"
                  onClick={() => setProfileMenuOpen((v) => !v)}
                >
                  <span className="avatar" aria-hidden="true">{user.name[0]?.toUpperCase()}</span>
                  <span className="profile-name">{user.name}</span>
                  <IconChevronDown />
                </button>
                {profileMenuOpen ? (
                  <div className="profile-menu" role="menu" aria-label="Account options">
                    <div className="profile-head">
                      <div className="profile-head-row">
                        <strong>{user.name}</strong>
                        {user.role === 'admin' ? <span className="role-badge">Admin</span> : null}
                      </div>
                      {user.email ? <small>{user.email}</small> : null}
                    </div>
                    <button
                      type="button"
                      role="menuitem"
                      className="profile-item"
                      onClick={() => { setProfileMenuOpen(false); setProfileEditOpen(true) }}
                    >
                      <IconUser /><span>Manage profile</span>
                    </button>
                    {user.role === 'admin' ? (
                      <button
                        type="button"
                        role="menuitem"
                        className="profile-item"
                        onClick={() => { setProfileMenuOpen(false); setSettingsOpen(true) }}
                      >
                        <IconSettings /><span>Settings</span>
                      </button>
                    ) : null}
                    <button
                      type="button"
                      role="menuitem"
                      className="profile-item danger"
                      onClick={logout}
                    >
                      <IconLogout /><span>Log out</span>
                    </button>
                  </div>
                ) : null}
              </div>
            ) : (
              <button className="btn primary" onClick={() => setAuthOpen(true)}>Log in</button>
            )}
          </div>
        </div>
      </header>

      {matches.length > 1 ? (
        <div className="picker" role="group" aria-label="Choose a match">
          {matches.map((x) => (
            <button key={x.id} className={`mchip${x.id === matchId ? ' on' : ''}`} aria-pressed={x.id === matchId} onClick={() => setMatchId(x.id)}>
              <span>{x.team_a} v {x.team_b}</span>
              <small>{x.status === 'live' ? 'Live now' : 'Not started'}</small>
            </button>
          ))}
        </div>
      ) : null}

      {m.offline ? <p className="banner" role="status">You're offline. Showing the last scoreboard saved on this device.</p> : null}
      <div className="sr" aria-live="polite" role="status">{announce}</div>

      {m.phase === 'error' ? (
        <div className="errorbox" role="alert">
          <h2>Can't load this match</h2>
          <p>{m.error}</p>
          <button className="btn primary" onClick={m.reload}>Try again</button>
        </div>
      ) : (
        <main id="main" className="layout">
          <div className="col-main">
            <Scoreboard view={m.view} match={m.match} balls={m.balls} loading={loading} reactions={m.reactions} onReact={m.sendReaction} />
            {(wide || tab === 'feed') && <Feed balls={m.balls} summaries={m.summaries} loading={loading} conn={m.conn} />}
          </div>
          {(wide || tab !== 'feed') && (
            <aside className="side">
              {wide ? tabs : null}
              <div className="panel">{panel}</div>
            </aside>
          )}
        </main>
      )}
      {!wide ? tabs : null}
      <AuthDialog open={authOpen} onClose={() => setAuthOpen(false)} onAuth={setUser} />
      <ProfileDialog
        open={profileEditOpen}
        user={user}
        onClose={() => setProfileEditOpen(false)}
        onSave={(updated) => { setUser(updated); m.refreshBoard() }}
      />
      <SettingsDialog
        open={settingsOpen}
        user={user}
        siteSettings={m.siteSettings}
        onSettingsChange={m.setSiteSettings}
        onClose={() => setSettingsOpen(false)}
      />
    </div>
  )
}
