const BASE = import.meta.env.VITE_API_BASE || ''
const TOKEN_KEY = 'kb:token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

export class ApiError extends Error {
  constructor(status, message, retryAfter) {
    super(message)
    this.status = status
    this.retryAfter = retryAfter
  }
}

async function req(path, { method = 'GET', body } = {}) {
  const headers = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let res
  try {
    res = await fetch(BASE + path, { method, headers, body: body ? JSON.stringify(body) : undefined })
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection.")
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(', ') : data.detail
    throw new ApiError(res.status, detail || `Request failed (${res.status})`, res.headers.get('Retry-After'))
  }
  return data
}

export const api = {
  matches: () => req('/api/matches'),
  state: (id) => req(`/api/matches/${id}/state`),
  summaries: (id) => req(`/api/matches/${id}/summaries`),
  leaderboard: (id) => req(`/api/matches/${id}/leaderboard?limit=50`),
  chatHistory: (id) => req(`/api/matches/${id}/chat?limit=50`),
  sendChat: (id, text) => req(`/api/matches/${id}/chat`, { method: 'POST', body: { text } }),
  ask: (id, question) => req(`/api/matches/${id}/ask`, { method: 'POST', body: { question } }),
  react: (id, emoji) => req(`/api/matches/${id}/react`, { method: 'POST', body: { emoji } }),
  predict: (id, body) => req(`/api/matches/${id}/predictions`, { method: 'POST', body }),
  myPredictions: (id) => req(`/api/matches/${id}/predictions/me`),
  login: (body) => req('/api/auth/login', { method: 'POST', body }),
  signup: (body) => req('/api/auth/signup', { method: 'POST', body }),
  me: () => req('/api/auth/me'),
  updateProfile: (body) => req('/api/auth/me', { method: 'PATCH', body }),
  settings: () => req('/api/settings'),
  updateSettings: (body) => req('/api/admin/settings', { method: 'PATCH', body }),
  adminUsers: () => req('/api/admin/users'),
  setUserBan: (uid, isBanned) => req(`/api/admin/users/${uid}`, { method: 'PATCH', body: { is_banned: isBanned } }),
}

export function wsUrl(matchId, since) {
  const base = BASE ? new URL(BASE) : window.location
  const proto = base.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${base.host}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`
}
