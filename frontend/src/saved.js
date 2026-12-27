// The last menu seen for each week, kept on the phone so Plan and Meal show at once while the
// free server wakes up (about 50 s). Only for looking: pages keep changes off until the real
// menu arrives, and every number still comes from the API. Decision: docs/decisions/0032-slow-start.md
import { monday, today } from './foods.js'

const KEY = 'menus' // { built, weeks: { start: menu } }

function read() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY))
    // Another version of the app may expect other fields in a menu, so its copies are dropped.
    return saved?.built === __BUILT__ ? saved.weeks : {}
  } catch {
    return {}
  }
}

export const savedMenu = (start) => read()[start] ?? null

export function saveMenu(menu) {
  if (menu.days.length === 0) return
  const weeks = { ...read(), [menu.start]: menu }
  for (const start of Object.keys(weeks)) if (start < monday(today())) delete weeks[start]
  try {
    localStorage.setItem(KEY, JSON.stringify({ built: __BUILT__, weeks }))
  } catch {
    // storage blocked or full: the page waits for the server, as before
  }
}
