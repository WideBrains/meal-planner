// Thin fetch wrapper. The backend URL comes from VITE_API_URL so the deployed build can point
// at the hosted API without code changes.
// Every request carries the shared app token typed once on the phone (decision 0020). It is
// kept in localStorage, never built into the bundle: VITE_* values are public on GitHub Pages.
const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const TOKEN_KEY = 'appToken'
// Fired on a 401 so App can show the token form; pages only see a thrown error.
export const TOKEN_NEEDED_EVENT = 'app-token-needed'

// try/catch: storage can be blocked (private mode); then the token lives for this page only.
let memoryToken = ''
function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || ''
  } catch {
    return memoryToken
  }
}

export function setToken(token) {
  memoryToken = token
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    // storage blocked: memoryToken still works until the page reloads
  }
}

function authHeaders() {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

// Turn FastAPI's error body into one readable message. `detail` is a string (404/409), a list
// of pydantic errors (422 on a form), a list of {row, error} (422 on CSV import), or a list of
// plain strings (recipe checks and LLM failures, 422/502).
function errorMessage(res, body) {
  const d = body?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) {
    return d
      .map((e) =>
        typeof e === 'string'
          ? e
          : e.row
            ? `Row ${e.row}${e.name ? ` (${e.name})` : ''}: ${e.error}`
            : `${e.loc.slice(1).join('.')}: ${e.msg}`,
      )
      .join('\n')
  }
  return `${res.status} ${res.statusText}`
}

async function handle(res) {
  if (res.status === 204) return null
  if (res.status === 401) {
    // Wrong or missing token: forget it and ask again (locally, with auth off, never happens).
    setToken('')
    window.dispatchEvent(new Event(TOKEN_NEEDED_EVENT))
    throw new Error('App token needed')
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new Error(errorMessage(res, body))
  return body
}

// The free server sleeps when idle and needs about a minute to start (0032). While it starts, a
// request can hang or fail, and a failed change can't just be sent twice, so after a quiet spell
// /health is asked until it answers, and only then the real request goes out, once.
const AWAKE_MS = 10 * 60_000 // Render stops it after 15 idle minutes
const WAKE_MAX_MS = 100_000 // measured 47 to 53 s; past this something else is wrong
const KNOCK_MS = 30_000 // iOS drops a request after 60 s
const UNREACHABLE = "Can't reach the server. Check your connection and try again."
let lastReply = 0
let waking = null

async function knock() {
  const until = Date.now() + WAKE_MAX_MS
  while (navigator.onLine && Date.now() < until) {
    try {
      const res = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(KNOCK_MS) })
      if (res.ok) {
        lastReply = Date.now()
        return
      }
    } catch {
      // still starting, or no signal: they look the same from here
    }
    await new Promise((r) => setTimeout(r, 2000))
  }
  throw new Error(UNREACHABLE)
}

async function request(path, options) {
  if (Date.now() - lastReply > AWAKE_MS) {
    waking ??= knock().finally(() => {
      waking = null
    })
    await waking
  }
  let res
  try {
    res = await fetch(`${API_URL}${path}`, options)
  } catch {
    lastReply = 0
    throw new Error(UNREACHABLE)
  }
  lastReply = Date.now()
  return handle(res)
}

export const apiGet = (path) => request(path, { headers: authHeaders() })

// JSON by default; pass a string plus contentType for raw bodies such as CSV text.
export function apiSend(method, path, body, contentType = 'application/json') {
  return request(path, {
    method,
    headers: body === undefined ? authHeaders() : { ...authHeaders(), 'Content-Type': contentType },
    body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
  })
}
