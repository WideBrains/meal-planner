// What the phone keeps, so pages open from it at once, also with no signal: menus, shopping lists,
// foods, dishes, recipes. The server stays the only place that computes: this is a copy of its
// answers, replaced whenever it answers again. Decision: docs/decisions/0033-saved-on-the-phone.md
import { useEffect, useState, useSyncExternalStore } from 'react'
import { apiGet, apiSend } from './api.js'
import { addDays, monday, today } from './foods.js'

// Raise the number when an API answer a page reads changes shape: older copies are then ignored.
const PREFIX = 'saved1:'

export const menuPath = (start) => `/menu?start=${start}`
export const shopPath = (start) => `/menu/shopping?start=${start}`
export const prefPath = (id) => `/ingredients/${id}/pref`

// --- The copies ---------------------------------------------------------------------------

const memory = new Map() // path -> answer; also what makes blocked storage harmless
const listeners = new Set()
const tell = () => listeners.forEach((f) => f())
function subscribe(f) {
  listeners.add(f)
  return () => listeners.delete(f)
}

export function saved(path) {
  if (path === null) return null
  if (!memory.has(path)) {
    let data = null
    try {
      data = JSON.parse(localStorage.getItem(PREFIX + path))
    } catch {
      // storage blocked or the copy is broken: wait for the server
    }
    memory.set(path, data)
  }
  return memory.get(path)
}

export function save(path, data) {
  memory.set(path, data)
  try {
    localStorage.setItem(PREFIX + path, JSON.stringify(data))
  } catch {
    // storage blocked or full: it still works until the app closes
  }
  tell()
}

export const useCopy = (path) => useSyncExternalStore(subscribe, () => saved(path))

// --- Changes and loads --------------------------------------------------------------------

// Changes go one after the other, and a load that overlaps one is done again. Otherwise a slow
// answer from before a swap could put the old dish back on the screen.
let queue = Promise.resolve()
let changes = 0
function inTurn(request) {
  changes++
  const result = queue.then(request)
  queue = result.catch(() => {})
  return result
}

const loading = {}
export function load(path) {
  loading[path] ??= (async () => {
    let data, before
    do {
      let last
      do {
        last = queue
        await last
      } while (last !== queue)
      before = changes
      data = await apiGet(path)
    } while (before !== changes)
    save(path, data)
    return data
  })().finally(() => {
    delete loading[path]
  })
  return loading[path]
}

let pending = 0
export const usePending = () => useSyncExternalStore(subscribe, () => pending)

// apiSend for anything that changes my data: the copies are refreshed afterwards.
export async function change(method, path, body, contentType) {
  pending++
  tell()
  try {
    const answer = await inTurn(() => apiSend(method, path, body, contentType))
    refresh()
    return answer
  } finally {
    pending--
    tell()
  }
}

// The menu endpoints answer with the week's new menu.
export async function changeMenu(path, body) {
  const menu = await change('POST', path, body)
  save(menuPath(menu.start), menu)
  return menu
}

// Heart or rate a dish: shown at once everywhere, put back if the server can't take it.
export async function setDish(id, key, value, old) {
  const mark = (v) => {
    const dishes = saved('/dishes')
    if (dishes)
      save(
        '/dishes',
        dishes.map((d) => (d.id === id ? { ...d, [key]: v } : d)),
      )
    for (const [path, menu] of [...memory]) {
      if (!path.startsWith(menuPath('')) || !menu) continue
      const meals = (d) => d.meals.map((m) => (m.dish_id === id ? { ...m, [key]: v } : m))
      save(path, { ...menu, days: menu.days.map((d) => ({ ...d, meals: meals(d) })) })
    }
  }
  mark(value)
  try {
    await change('PUT', `/dishes/${id}/${key}`, { [key]: value })
  } catch (e) {
    mark(old)
    throw e
  }
}

// One answer for a page: the copy at once, then the server's.
export function useSaved(path) {
  const data = useCopy(path)
  const [error, setError] = useState(null)
  const [loaded, setLoaded] = useState(false)
  useEffect(() => {
    let current = true
    setError(null)
    setLoaded(false)
    if (path !== null)
      load(path)
        .then(() => current && setLoaded(true))
        .catch((e) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [path])
  return { data, error, loaded }
}

// --- Weeks --------------------------------------------------------------------------------

// One planning request per week at a time: two at once would both try to fill the same empty week.
const planning = {}
function generate(start) {
  planning[start] ??= inTurn(() => apiSend('POST', '/menu/generate', { start, today: today() }))
    .then((menu) => {
      save(menuPath(start), menu)
      return menu
    })
    .finally(() => {
      delete planning[start]
    })
  return planning[start]
}

// A week's menu, planned first if it is this week or the next. Weeks further ahead stay empty, so
// looking around doesn't use up dishes.
export async function loadWeek(start, onPlanning = () => {}) {
  const menu = await load(menuPath(start))
  const thisWeek = monday(today())
  if (menu.days.length > 0 || start < thisWeek || start > addDays(thisWeek, 7)) return menu
  onPlanning()
  return generate(start)
}

// --- Keeping it all up to date ------------------------------------------------------------

async function refreshAll() {
  const start = monday(today())
  const next = addDays(start, 7)
  // Friday: early enough to shop at the weekend, late enough to know this week's changes.
  const planNext = today() >= addDays(start, 4)
  const menus = [await loadWeek(start), await (planNext ? loadWeek(next) : load(menuPath(next)))]
  const lists = [shopPath(start), shopPath(next), '/ingredients', '/dishes', '/recipes']
  await Promise.all(lists.map(load))

  const ids = [
    ...menus.flatMap((m) => m.days.flatMap((d) => d.meals.map((x) => x.recipe_id))),
    ...saved('/recipes').map((r) => r.id),
  ]
  const recipes = [...new Set(ids)].map((id) => `/recipes/${id}`)
  // One at a time, and only new ones: a saved recipe doesn't change, and the server is small.
  for (const path of recipes) if (!saved(path)) await load(path)

  const keep = new Set([menuPath(start), menuPath(next), ...lists, ...recipes].map((p) => PREFIX + p))
  try {
    for (const key of Object.keys(localStorage)) {
      const mine = key === 'menus' || key.startsWith('saved') // 'menus' is from 0032
      if (mine && !keep.has(key) && !(key.startsWith(PREFIX) && key.endsWith('/pref')))
        localStorage.removeItem(key)
    }
  } catch {
    // storage blocked: nothing to tidy
  }
}

let refreshing = false
let again = false
export async function refresh() {
  again = true
  if (refreshing) return
  refreshing = true
  while (again) {
    again = false
    await refreshAll().catch(() => {}) // the page I'm on shows its own error
  }
  refreshing = false
}
