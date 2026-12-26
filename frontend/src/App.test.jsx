import { render, screen, waitFor, act, fireEvent } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'

const ball = (seq, over = {}) => ({
  type: 'ball', seq, match_id: 'demo', game: 1, innings: 1, over: 0, ball: seq, batting_team: 'Kalinga Kings',
  batter: 'A. Mohanty', non_striker: 'R. Das', bowler: 'Z. Shaikh', batter_runs: seq === 2 ? 4 : 1, extras: 0, extra_type: null,
  runs: seq === 2 ? 4 : 1, legal: true, wicket: false, wicket_kind: null, dismissed: null, innings_end: false,
  commentary: `Commentary ${seq}`, score: { runs: seq === 2 ? 5 : seq, wickets: 0, legal_balls: seq, overs: `0.${seq}`, run_rate: 6 }, ...over,
})

class FakeWS {
  static last
  constructor(url) { this.url = url; this.readyState = 1; FakeWS.last = this; setTimeout(() => this.onopen?.(), 0) }
  send() {}
  close() { this.readyState = 3; this.onclose?.() }
}

beforeEach(() => {
  globalThis.WebSocket = FakeWS
  const state = { match: { id: 'demo', title: 'Kalinga Kings vs Deccan Dynamos', overs: 10, status: 'live' }, last_seq: 2, balls: [ball(1), ball(2)] }
  globalThis.fetch = vi.fn(async (url) => {
    const u = String(url)
    const body = u.endsWith('/state') ? state : u.includes('/leaderboard') ? { leaderboard: [] } : u.includes('/chat') ? { messages: [] }
      : u.includes('/summaries') ? { summaries: [] } : u.endsWith('/api/matches') ? { matches: [state.match] } : {}
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => body }
  })
})
afterEach(() => { vi.restoreAllMocks(); localStorage.clear(); delete document.documentElement.dataset.theme })

test('shows the live score, then a new ball arrives over the socket and reconnect asks for the last seq', async () => {
  render(<App />)
  await waitFor(() => expect(screen.getByLabelText('5 for 0')).toBeTruthy())
  expect(FakeWS.last.url).toContain('since=2')
  act(() => FakeWS.last.onmessage({ data: JSON.stringify(ball(3, { score: { runs: 11, wickets: 1, legal_balls: 3, overs: '0.3', run_rate: 22 }, wicket: true, dismissed: 'A. Mohanty', wicket_kind: 'bowled' })) }))
  await waitFor(() => expect(screen.getByLabelText('11 for 1')).toBeTruthy())
  const first = FakeWS.last
  act(() => first.close()) // the network drops
  await waitFor(() => expect(screen.getAllByText('Reconnecting').length).toBeGreaterThan(0))
})

test('shows an error state with retry when the match cannot load', async () => {
  globalThis.fetch = vi.fn(async () => { throw new Error('down') })
  render(<App />)
  await waitFor(() => expect(screen.getByText("Can't load this match")).toBeTruthy())
  expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
})

test('toggles between white and dark mode and persists the choice', async () => {
  const { unmount } = render(<App />)
  await waitFor(() => expect(screen.getByLabelText('5 for 0')).toBeTruthy())
  const whiteBtn = screen.getByRole('button', { name: 'White mode' })
  const darkBtn = screen.getByRole('button', { name: 'Dark mode' })

  expect(document.documentElement.dataset.theme).toBe('light')
  expect(whiteBtn.getAttribute('aria-pressed')).toBe('true')
  expect(darkBtn.getAttribute('aria-pressed')).toBe('false')

  fireEvent.click(darkBtn)
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(localStorage.getItem('kb:theme')).toBe('dark')
  expect(darkBtn.getAttribute('aria-pressed')).toBe('true')

  unmount()
  render(<App />)
  await waitFor(() => expect(screen.getByLabelText('5 for 0')).toBeTruthy())
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(screen.getByRole('button', { name: 'Dark mode' }).getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(screen.getByRole('button', { name: 'White mode' }))
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(localStorage.getItem('kb:theme')).toBe('light')
})

test('renders the top banner with Krikbuzz logo, header controls, and winter snowfall layers', async () => {
  render(<App />)
  await waitFor(() => expect(screen.getByLabelText('5 for 0')).toBeTruthy())
  const banner = document.querySelector('header.top-banner')
  expect(banner).toBeTruthy()
  expect(banner.querySelector('svg.brand-logo')).toBeTruthy()
  expect(banner.textContent).toContain('Krikbuzz')
  expect(banner.querySelector('.conn')).toBeTruthy()
  expect(banner.querySelector('.mode-switch')).toBeTruthy()
  expect(banner.querySelector('button.btn.primary')).toBeTruthy()
  expect(banner.querySelector('.snow-banner')?.getAttribute('aria-hidden')).toBe('true')
  expect(document.querySelector('.hero .snow-hero')?.getAttribute('aria-hidden')).toBe('true')
  expect(document.querySelector('.app > .snow-page')?.getAttribute('aria-hidden')).toBe('true')
})

test('shows win probability in chase, share summary, live reactions, and Stats scorecard tab', async () => {
  const chaseState = {
    match: { id: 'demo', title: 'Kalinga Kings vs Deccan Dynamos', team_a: 'Kalinga Kings', team_b: 'Deccan Dynamos', overs: 10, status: 'live' },
    last_seq: 3,
    balls: [
      ball(1, { innings: 1, batting_team: 'Kalinga Kings', innings_end: true, score: { runs: 80, wickets: 4, legal_balls: 60, overs: '10.0', run_rate: 8 } }),
      ball(2, { innings: 2, batting_team: 'Deccan Dynamos', batter: 'V. Rao', runs: 4, batter_runs: 4, score: { runs: 4, wickets: 0, legal_balls: 1, overs: '0.1', run_rate: 24 } }),
      ball(3, { innings: 2, batting_team: 'Deccan Dynamos', batter: 'V. Rao', wicket: true, dismissed: 'V. Rao', wicket_kind: 'bowled', runs: 0, batter_runs: 0, score: { runs: 4, wickets: 1, legal_balls: 2, overs: '0.2', run_rate: 12 } }),
    ],
  }
  const writeText = vi.fn(async () => {})
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })

  globalThis.fetch = vi.fn(async (url, opts) => {
    const u = String(url)
    if (u.endsWith('/react') && opts?.method === 'POST') {
      return { ok: true, status: 201, headers: { get: () => null }, json: async () => ({ type: 'reaction', id: 'r-1', emoji: '🔥', name: 'Fan' }) }
    }
    const body = u.endsWith('/state') ? chaseState : u.includes('/leaderboard') ? { leaderboard: [] } : u.includes('/chat') ? { messages: [] }
      : u.includes('/summaries') ? { summaries: [] } : u.endsWith('/api/matches') ? { matches: [chaseState.match] } : {}
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => body }
  })

  render(<App />)
  await waitFor(() => expect(screen.getByLabelText('4 for 1')).toBeTruthy())

  // Win probability bar renders during 2nd innings chase
  expect(screen.getByText('Win probability')).toBeTruthy()

  // Share button copies match score summary
  fireEvent.click(screen.getByRole('button', { name: 'Share match score' }))
  await waitFor(() => expect(writeText).toHaveBeenCalled())
  expect(writeText.mock.calls[0][0]).toContain('Deccan Dynamos 4/1')

  // Live fan reaction triggers POST /react and updates counter
  fireEvent.click(screen.getByRole('button', { name: 'React with 🔥' }))
  await waitFor(() => expect(screen.getByText('🔥 Fan')).toBeTruthy())

  // Stats tab shows batting, bowling, and fall of wickets
  fireEvent.click(screen.getByRole('tab', { name: 'Stats' }))
  await waitFor(() => expect(screen.getByText('Match scorecard')).toBeTruthy())
  expect(screen.getByText('Fall of wickets')).toBeTruthy()
  expect(document.querySelector('.stats-tab')?.textContent).toContain('Z. Shaikh')
})

test('opens profile menu instead of logging out, allows username change, and logs out via menu', async () => {
  localStorage.setItem('kb:token', 'tok-123')
  const baseFetch = globalThis.fetch
  globalThis.fetch = vi.fn(async (url, opts) => {
    const u = String(url)
    if (u.endsWith('/api/auth/me') && (!opts?.method || opts.method === 'GET')) {
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ user: { id: 7, name: 'Heetesh', email: 'h@test.dev', role: 'fan' } }) }
    }
    if (u.endsWith('/api/auth/me') && opts?.method === 'PATCH') {
      const body = JSON.parse(opts.body)
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ user: { id: 7, name: body.name, email: 'h@test.dev', role: 'fan' } }) }
    }
    return baseFetch(url, opts)
  })

  render(<App />)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Profile menu' })).toBeTruthy())

  // Clicking profile button opens options instead of immediately logging out
  fireEvent.click(screen.getByRole('button', { name: 'Profile menu' }))
  expect(screen.getByRole('menuitem', { name: 'Manage profile' })).toBeTruthy()
  expect(screen.getByRole('menuitem', { name: 'Log out' })).toBeTruthy()

  // Manage profile opens dialog and updates username
  fireEvent.click(screen.getByRole('menuitem', { name: 'Manage profile' }))
  const input = screen.getByLabelText('Username')
  fireEvent.change(input, { target: { value: 'CricketKing' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
  await waitFor(() => expect(screen.getByText('CricketKing')).toBeTruthy())

  // Log out option inside menu logs the user out
  fireEvent.click(screen.getByRole('button', { name: 'Profile menu' }))
  expect(screen.queryByRole('menuitem', { name: 'Settings' })).toBeNull()
  fireEvent.click(screen.getByRole('menuitem', { name: 'Log out' }))
  expect(screen.getByRole('button', { name: 'Log in' })).toBeTruthy()
})

test('admin opens Settings from profile menu to disable chat/predictions and ban users', async () => {
  localStorage.setItem('kb:token', 'admin-tok')
  const baseFetch = globalThis.fetch
  let currentSettings = { chat_enabled: true, predictions_enabled: true }
  let usersList = [
    { id: 1, name: 'Match Admin', email: 'admin@krikbuzz.live', role: 'admin', is_banned: false },
    { id: 2, name: 'Spammer', email: 'spam@test.dev', role: 'fan', is_banned: false },
  ]
  globalThis.fetch = vi.fn(async (url, opts) => {
    const u = String(url)
    if (u.endsWith('/api/auth/me')) {
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ user: usersList[0] }) }
    }
    if (u.endsWith('/api/settings')) {
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => currentSettings }
    }
    if (u.endsWith('/api/admin/settings') && opts?.method === 'PATCH') {
      currentSettings = { ...currentSettings, ...JSON.parse(opts.body) }
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => currentSettings }
    }
    if (u.endsWith('/api/admin/users')) {
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ users: usersList }) }
    }
    if (u.endsWith('/api/admin/users/2') && opts?.method === 'PATCH') {
      const { is_banned } = JSON.parse(opts.body)
      usersList = usersList.map((x) => (x.id === 2 ? { ...x, is_banned } : x))
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ user: usersList[1] }) }
    }
    return baseFetch(url, opts)
  })

  render(<App />)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Profile menu' })).toBeTruthy())
  fireEvent.click(screen.getByRole('button', { name: 'Profile menu' }))
  fireEvent.click(screen.getByRole('menuitem', { name: 'Settings' }))

  await waitFor(() => expect(screen.getByText('Admin settings')).toBeTruthy())
  await waitFor(() => expect(screen.getByText('Spammer')).toBeTruthy())

  fireEvent.click(screen.getByRole('switch', { name: 'Enable fan chat' }))
  await waitFor(() => expect(currentSettings.chat_enabled).toBe(false))

  fireEvent.click(screen.getByRole('switch', { name: 'Enable predictions' }))
  await waitFor(() => expect(currentSettings.predictions_enabled).toBe(false))

  fireEvent.click(screen.getByRole('button', { name: 'Ban' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Unban' })).toBeTruthy())

  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  fireEvent.click(screen.getByRole('tab', { name: 'Chat' }))
  expect(screen.getByText('Fan chat is currently disabled by an admin.')).toBeTruthy()
})
