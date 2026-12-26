// Food names, amounts and dates shared by the pages (decision 0023).

// What the backend accepts; same lists as ROLES, MEAL_TAGS and CATEGORIES in config.py.
export const ROLES = [
  ['base', 'Goes in dishes'],
  ['bridge', 'Tops up a day'],
  ['flavour', 'Adds flavour'],
]
export const MEAL_TAGS = ['breakfast', 'lunch', 'dinner', 'snack']
export const CATEGORIES = ['protein', 'carb', 'vegetable', 'fat', 'other']

// "Soya chunks (dry)" -> "Soya chunks": the bracket matters when editing, not when reading.
export const short = (name) => name.replace(/\s*\(.*?\)/g, '')

// For lists: the full name where two foods would otherwise look the same (two kinds of milk).
export function listName(food, all) {
  const name = short(food.name)
  return all.some((f) => f.id !== food.id && short(f.name) === name) ? food.name : name
}

export const grams = (g) => (g >= 1000 ? `${+(g / 1000).toFixed(2)} kg` : `${Math.round(g)} g`)
// Only for warnings: money stays off the screens until something is over budget (0025).
export const rupees = (v) => `₹${Math.round(v).toLocaleString('en-IN')}`
export const cap = (s) => s[0].toUpperCase() + s.slice(1)

// Local date as YYYY-MM-DD (toISOString would give UTC, which is yesterday before 5:30 IST).
function iso(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export const today = () => iso(new Date())

// The Monday of a day's week. Sunday isn't planned, so on Sunday it's the next day.
export function monday(day) {
  const d = new Date(`${day}T00:00`)
  d.setDate(d.getDate() + (d.getDay() === 0 ? 1 : 1 - d.getDay()))
  return iso(d)
}

export function addDays(day, n) {
  const d = new Date(`${day}T00:00`)
  d.setDate(d.getDate() + n)
  return iso(d)
}

export const dateText = (day, options) => new Date(`${day}T00:00`).toLocaleDateString('en-GB', options)
export const weekday = (day) => dateText(day, { weekday: 'short' })
export const longDay = (day) =>
  day === today() ? 'Today' : dateText(day, { weekday: 'long', day: 'numeric', month: 'short' })
export const weekText = (start) =>
  `${dateText(start, { day: 'numeric', month: 'short' })} to ${dateText(addDays(start, 5), { day: 'numeric', month: 'short' })}`

// Where a food is used in a week's menu: [{ date, meal, grams }]; meal is null for a top-up.
export function usesOf(menu, id) {
  return menu.days.flatMap((d) => [
    ...d.meals.flatMap((m) =>
      m.items.filter((i) => i.id === id).map((i) => ({ date: d.date, meal: m, grams: i.grams, amount: i.amount })),
    ),
    ...d.bridges.filter((b) => b.id === id).map((b) => ({ date: d.date, meal: null, grams: b.grams, amount: b.amount })),
  ])
}

// What swapping a meal needs to know, and the name its dish has if I undo (0025).
export const slotOf = (date, meal) => ({
  start: monday(date),
  date,
  meal_type: meal.meal_type,
  today: today(),
})
export const dishKey = (meal) => (meal.dish_id === null ? `r${meal.recipe_id}` : `d${meal.dish_id}`)
