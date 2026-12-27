// Plan: the home page (decisions 0023, 0025, 0028). The day's macros, the week's days, the day's
// meals as coloured cards (swipe left to replace, right to remove, heart to like) and what to
// prepare that evening for the next day.
// This week and next week plan themselves when opened. Every number comes from the API, and day
// totals already include the top-up.
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import {
  addDays,
  cap,
  dateText,
  dishKey,
  longDay,
  monday,
  short,
  slotOf,
  today,
  weekday,
  weekText,
} from '../foods.js'
import { savedMenu, saveMenu } from '../saved.js'
import { Heart, Icon, MEAL_COLOR, MacroRing, Macros } from '../ui.jsx'

const SWIPE_PX = 90 // far enough that scrolling with a slanted thumb never triggers it
const UNDO_MS = 8000
const WAKING_MS = 1500 // an awake server answers sooner; past this it is probably starting up
const HINT = 'swiped' // set after my first swipe, then the hint goes away
const PREP = 'prep' // { date: [ticked titles] }

// One planning request per week at a time: React's dev mode runs effects twice, and two at once
// would both try to fill the same empty week.
const planning = {}
function generate(start) {
  planning[start] ??= apiSend('POST', '/menu/generate', { start, today: today() }).finally(() => {
    delete planning[start]
  })
  return planning[start]
}

// A week's menu, planned first if it is this week or the next. Weeks further ahead stay empty, so
// looking around doesn't use up dishes.
async function loadWeek(start, onPlanning = () => {}) {
  const menu = await apiGet(`/menu?start=${start}`)
  const thisWeek = monday(today())
  if (menu.days.length > 0 || start < thisWeek || start > addDays(thisWeek, 7)) return menu
  onPlanning()
  return generate(start)
}

// A card I can push left or right. The vertical direction stays with the page (touch-action), so
// scrolling works as usual. `left` and `right` return a promise; undefined = not possible.
function SwipeCard({ left, right, disabled, children }) {
  const [x, setX] = useState(0)
  const [held, setHeld] = useState(false)
  const from = useRef(null) // where the finger went down
  const dragged = useRef(false)

  const limit = (dx) => (dx < 0 ? (left ? dx : 0) : right ? dx : 0)

  function down(e) {
    dragged.current = false
    if (!disabled && e.button === 0) from.current = e.clientX
  }
  function move(e) {
    if (from.current === null) return
    const dx = e.clientX - from.current
    if (!dragged.current) {
      if (Math.abs(dx) < 10) return
      dragged.current = true
      setHeld(true)
      e.currentTarget.setPointerCapture(e.pointerId)
    }
    setX(limit(dx))
  }
  async function up(e) {
    if (from.current === null) return
    const dx = limit(e.clientX - from.current)
    from.current = null
    setHeld(false)
    const go = dragged.current && Math.abs(dx) >= SWIPE_PX && (dx < 0 ? left : right)
    if (!go) return setX(0)
    setX(Math.sign(dx) * e.currentTarget.offsetWidth)
    await go()
    setX(0) // a new dish is a new card; this brings back the old one if it failed
  }
  function cancel() {
    from.current = null
    setHeld(false)
    setX(0)
  }

  return (
    <div className="swipe">
      {x !== 0 && (
        <span className={x < 0 ? 'swipe-under end' : 'swipe-under'} aria-hidden="true">
          {x < 0 ? 'Replace' : 'Remove'}
        </span>
      )}
      <div
        className="swipe-card"
        style={{ transform: `translateX(${x}px)`, transition: held ? 'none' : undefined }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={cancel}
        onDragStart={(e) => e.preventDefault()}
        onClickCapture={(e) => {
          if (!dragged.current) return
          e.preventDefault() // the end of a swipe isn't a tap on the link
          e.stopPropagation()
        }}
      >
        {children}
      </div>
    </div>
  )
}

function readPrep() {
  try {
    return JSON.parse(localStorage.getItem(PREP)) || {}
  } catch {
    return {}
  }
}

// What to start the evening before `day`. Ticks are a note to myself and stay on this phone; they
// go by the text, so a changed amount shows up unticked.
function Prep({ title, day }) {
  const [ticks, setTicks] = useState(readPrep)
  if (!day?.prep.length) return null
  const done = ticks[day.date] ?? []
  function toggle(t) {
    const mine = done.includes(t) ? done.filter((x) => x !== t) : [...done, t]
    const kept = Object.entries(ticks).filter(([d]) => d >= today())
    const next = { ...Object.fromEntries(kept), [day.date]: mine }
    setTicks(next)
    localStorage.setItem(PREP, JSON.stringify(next))
  }
  return (
    <section className="card outlined prep" aria-label={title}>
      <div className="prep-head">
        <span>
          <Icon name="moon" />
        </span>
        <div>
          <h2>{title}</h2>
          <p>For {dateText(day.date, { weekday: 'long' })}</p>
        </div>
      </div>
      <div>
        {day.prep.map((p) => (
          <button
            key={p.title}
            type="button"
            role="checkbox"
            aria-checked={done.includes(p.title)}
            className="line"
            onClick={() => toggle(p.title)}
          >
            <i className="tick">{done.includes(p.title) && <Icon name="check" size={15} width={3} />}</i>
            <span>
              {p.title}
              <small>{p.detail}</small>
            </span>
          </button>
        ))}
      </div>
    </section>
  )
}

function TopUp({ day }) {
  if (day.bridges.length === 0) return null
  const rest = (k) =>
    Math.max(
      0,
      day.meals.reduce((left, m) => left - m[k], day[k]),
    )
  const macros = {
    kcal: rest('kcal'),
    protein_g: rest('protein_g'),
    carbs_g: rest('carbs_g'),
    fat_g: rest('fat_g'),
  }
  // The snack card: what tops the day up to its numbers. Grey, as it is the one card I don't cook.
  return (
    <div className="card tone meal" style={{ '--c': MEAL_COLOR.snack }}>
      <div>
        <p className="label">Snack, to top up the day</p>
        <h2>
          {day.bridges.map((b, i) => (
            <span key={b.id}>
              {i > 0 && ' and '}
              <Link to={`/kitchen/${b.id}?week=${day.date}`}>{short(b.name)}</Link>{' '}
              <span className="nowrap">{b.amount}</span>
            </span>
          ))}
        </h2>
      </div>
      <Macros of={macros} />
    </div>
  )
}

export default function Plan() {
  // The day is in the URL, so coming back from a meal shows the same day.
  const [params, setParams] = useSearchParams()
  const picked = params.get('day') || today()
  const start = monday(picked)
  const date = picked < start ? start : picked // on Sunday, show Monday
  const saturday = addDays(start, 5)
  const [menu, setMenu] = useState(() => savedMenu(start))
  const [fresh, setFresh] = useState(false) // false while the menu is the phone's saved copy
  const [waking, setWaking] = useState(false)
  const [after, setAfter] = useState(null) // next week's menu, loaded on a Saturday for its prep
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null) // 'plan' | 'change' | null
  const [toast, setToast] = useState(null) // { text, undo }
  const [hint, setHint] = useState(() => !localStorage.getItem(HINT))
  const shown = useRef(start) // replies for a week I've left are dropped
  const days = useRef(null)

  // The chosen day's pill stays in view; on a phone only four fit. Scrolling the row itself, not
  // scrollIntoView, so the page doesn't jump.
  useEffect(() => {
    const row = days.current
    const pill = row?.querySelector('[aria-pressed="true"]')
    if (pill) row.scrollTo({ left: pill.offsetLeft - (row.clientWidth - pill.offsetWidth) / 2 })
  }, [date])

  async function run(request) {
    const week = start
    const here = () => shown.current === week
    setError(null)
    try {
      const m = await request()
      if (here()) {
        setMenu(m)
        setFresh(true)
      }
      return here()
    } catch (e) {
      if (here()) setError(e.message)
      return false
    } finally {
      if (here()) setBusy(null)
    }
  }
  const load = () => run(() => loadWeek(start, () => shown.current === start && setBusy('plan')))

  useEffect(() => {
    shown.current = start
    setMenu(savedMenu(start))
    setFresh(false)
    setAfter(savedMenu(addDays(start, 7)))
    setToast(null)
    setBusy(null)
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start])

  useEffect(() => {
    if (fresh && menu) saveMenu(menu)
  }, [fresh, menu])

  useEffect(() => {
    setWaking(false)
    if (fresh || error) return
    const timer = setTimeout(() => setWaking(true), WAKING_MS)
    return () => clearTimeout(timer)
  }, [fresh, error, start])

  // Saturday's evening jobs are for Monday, which is in the next week.
  const planned = fresh && menu?.days.length > 0
  useEffect(() => {
    if (date !== saturday || !planned) return
    let current = true
    loadWeek(addDays(start, 7))
      .then((m) => {
        saveMenu(m)
        if (current) setAfter(m)
      })
      .catch(() => {}) // the same error shows when I open that week
    return () => {
      current = false
    }
  }, [date, saturday, start, planned])

  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), UNDO_MS)
    return () => clearTimeout(timer)
  }, [toast])

  const rate = (meal, rating) => apiSend('PUT', `/dishes/${meal.dish_id}/rating`, { rating })

  // The heart shows at once; on failure it flips back and says why.
  async function like(meal, favourite) {
    const mark = (on) =>
      setMenu((m) => ({
        ...m,
        days: m.days.map((d) => ({
          ...d,
          meals: d.meals.map((x) => (x.dish_id === meal.dish_id ? { ...x, favourite: on } : x)),
        })),
      }))
    mark(favourite)
    try {
      await apiSend('PUT', `/dishes/${meal.dish_id}/favourite`, { favourite })
    } catch (e) {
      mark(!favourite)
      setError(e.message)
    }
  }

  // Replace for this day only, or remove from the mix for good. Undo puts the same dish back.
  async function change(meal, remove) {
    setBusy('change')
    setToast(null)
    setHint(false)
    localStorage.setItem(HINT, '1')
    const slot = slotOf(date, meal)
    const ok = await run(async () => {
      if (remove) await rate(meal, 'never')
      try {
        return await apiSend('POST', '/menu/swap', slot)
      } catch (e) {
        if (remove) await rate(meal, meal.rating) // nothing to replace it with: keep it
        throw e
      }
    })
    if (!ok) return
    setToast({
      text: remove ? `${meal.name} removed for good` : `${meal.name} replaced`,
      undo: () => {
        setToast(null)
        setBusy('change')
        run(async () => {
          if (remove) await rate(meal, meal.rating)
          return apiSend('POST', '/menu/swap', { ...slot, put: dishKey(meal) })
        })
      },
    })
  }

  // Replace, not push: Back should leave the page, not step through every day I looked at.
  function show(day) {
    setToast(null)
    setParams({ day }, { replace: true })
  }
  const day = menu?.days.find((d) => d.date === date)
  const next = (date === saturday ? after : menu)?.days.find((d) => d.date > date)
  // On Sunday the page shows Monday, so Monday's own jobs are tonight's.
  const sunday = addDays(today(), 1) === date && monday(today()) === date
  const past = date < today()

  const goal = menu && { kcal: menu.daily_kcal_max, protein_g: menu.daily_protein_aim }
  return (
    <section>
      <div className="split-head" style={{ marginBottom: 16 }}>
        <h1>{date === today() ? "Today's plate" : `${dateText(date, { weekday: 'long' })}'s plate`}</h1>
        <Link to="/settings" className="round small" aria-label="Settings">
          <Icon name="gear" />
        </Link>
      </div>
      {day ? (
        <MacroRing of={day} goal={goal} />
      ) : (
        <p className="card muted">
          {error
            ? 'No plan to show.'
            : !menu
              ? busy === 'plan'
                ? 'Planning your week…'
                : 'Loading…'
              : saturday < today() || past
                ? 'Nothing was planned for this day.'
                : 'Not planned yet. A week plans itself from the week before.'}
        </p>
      )}

      <p className="week-label">{weekText(start)}</p>
      <div className="days" ref={days}>
        <button
          type="button"
          className="round"
          aria-label="Previous week"
          onClick={() => show(addDays(start, -7))}
        >
          <Icon name="back" size={18} />
        </button>
        {[0, 1, 2, 3, 4, 5].map((n) => {
          const d = addDays(start, n)
          return (
            <button
              key={d}
              type="button"
              aria-pressed={d === date}
              aria-label={longDay(d)}
              onClick={() => show(d)}
            >
              {weekday(d)} {dateText(d, { day: 'numeric' })}
              {d === today() && (
                <>
                  <br />
                  Today
                </>
              )}
            </button>
          )
        })}
        <button
          type="button"
          className="round"
          aria-label="Next week"
          onClick={() => show(addDays(start, 7))}
        >
          <Icon name="chevron" size={18} />
        </button>
      </div>

      {error && <p className="error pre">{error}</p>}
      {error && !fresh && (
        <button type="button" className="button primary" onClick={load}>
          Try again
        </button>
      )}
      {menu?.notes.map((n) => (
        <p key={n} className="card">
          {n}
        </p>
      ))}
      {menu?.rule_errors.length > 0 && (
        <div className="warning">
          This week has a problem. Replacing a meal can fix it:
          <ul>
            {menu.rule_errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </div>
      )}

      {day && (
        <>
          {sunday && <Prep key={`tonight-${date}`} title="Prepare tonight" day={day} />}
          {day.protein_short_g > 0 && (
            <p className="warning">
              {day.protein_short_g} g below your {menu.daily_protein_min} g protein minimum.
            </p>
          )}
          {day.meals.map((m) => {
            const fixed = m.locked || past
            return (
              <SwipeCard
                key={`${date}-${m.meal_type}-${m.recipe_id}`}
                disabled={busy !== null || !fresh}
                left={fixed ? undefined : () => change(m, false)}
                right={fixed || m.dish_id === null ? undefined : () => change(m, true)}
              >
                <Link
                  className="card tone meal"
                  style={{ '--c': MEAL_COLOR[m.meal_type] }}
                  draggable="false"
                  to={`/plan/${date}/${m.meal_type}`}
                >
                  <div className="hero-head">
                    <div>
                      <p className="label">
                        {cap(m.meal_type)}
                        {m.locked && <span className="kept">, kept</span>}
                      </p>
                      <h2>{m.name}</h2>
                    </div>
                    {m.dish_id !== null && (
                      <Heart
                        on={m.favourite}
                        disabled={!fresh}
                        label={`Like ${m.name}`}
                        onToggle={(on) => like(m, on)}
                      />
                    )}
                  </div>
                  <Macros of={m} />
                </Link>
              </SwipeCard>
            )
          })}
          <TopUp day={day} />
          {hint && !past && (
            <p className="muted small">Swipe a meal left to replace it, right to remove it for good.</p>
          )}
          <Prep
            key={`next-${date}`}
            title={
              date === today()
                ? 'Prepare tonight'
                : `Prepare on ${dateText(date, { weekday: 'long' })} evening`
            }
            day={next}
          />
        </>
      )}

      <div className="toast-space" role="status">
        {waking && busy !== 'plan' && (
          <div className="toast">
            <span>{menu ? 'Saved plan. Waking the server…' : 'Waking the server, up to a minute…'}</span>
          </div>
        )}
        {toast && (
          <div className="toast">
            <span>{toast.text}</span>
            <button type="button" onClick={toast.undo}>
              Undo
            </button>
          </div>
        )}
      </div>
    </section>
  )
}
