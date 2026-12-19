// Food colours, names and dates shared by the pages. Colour means food (decision 0023): a main
// protein has the same colour on every screen, so a repetitive week shows at a glance.

// What the backend accepts; same lists as ROLES, MEAL_TAGS and CATEGORIES in config.py.
export const ROLES = [
  ['base', 'Goes in dishes'],
  ['bridge', 'Tops up a day'],
  ['flavour', 'Adds flavour'],
]
export const MEAL_TAGS = ['breakfast', 'lunch', 'dinner', 'snack']
export const CATEGORIES = ['protein', 'carb', 'vegetable', 'fat', 'other']

const LIGHT = '#FFFFFF'
const DARK = '#101915'
// First match wins, so "soya milk" is soya, not milk. White text reads at 4.5:1 or better on each
// colour except the two light ones, which take dark text.
const KNOWN = [
  [['tofu'], '#34718C', LIGHT],
  [['soya', 'soy'], '#A8336A', LIGHT],
  [['paneer'], '#D09A2C', DARK],
  [['egg'], '#BE5033', LIGHT],
  [['dal', 'rajma', 'chana', 'bean', 'chickpea', 'lobia', 'besan', 'moong', 'masoor'], '#2A7550', LIGHT],
  [['milk', 'curd', 'yogurt', 'yoghurt', 'skyr'], '#D8D3C2', DARK],
]
// For foods I add later. Picked by a hash of the name: stable, with nothing to store.
const SPARE = ['#6C5BB0', '#71722A', '#8F5A3A']

// { background, color } for a food, ready for a style prop. No name = no main protein.
export function foodStyle(name) {
  if (!name) return { background: 'var(--panel)', color: 'var(--ink)' }
  const n = name.toLowerCase()
  const hit = KNOWN.find(([words]) => words.some((w) => n.includes(w)))
  if (hit) return { background: hit[1], color: hit[2] }
  const hash = [...n].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 0)
  return { background: SPARE[hash % SPARE.length], color: LIGHT }
}

// "Soya chunks (dry)" -> "Soya chunks": the bracket matters when editing, not when reading.
export const short = (name) => name.replace(/\s*\(.*?\)/g, '')

// For lists: the full name where two foods would otherwise look the same (two kinds of milk).
export function listName(food, all) {
  const name = short(food.name)
  return all.some((f) => f.id !== food.id && short(f.name) === name) ? food.name : name
}

export const grams = (g) => (g >= 1000 ? `${+(g / 1000).toFixed(2)} kg` : `${Math.round(g)} g`)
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
      m.items.filter((i) => i.id === id).map((i) => ({ date: d.date, meal: m, grams: i.grams })),
    ),
    ...d.bridges.filter((b) => b.id === id).map((b) => ({ date: d.date, meal: null, grams: b.grams })),
  ])
}

// Only proteins get a colour in lists: if every vegetable had one, colour would stop meaning much.
export const markColor = (food) =>
  food.category === 'protein' ? foodStyle(food.name).background : 'var(--panel-2)'
