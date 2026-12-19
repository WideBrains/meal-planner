// Plan: the home page (decision 0023). Six columns show the week as food colours; below them is
// the chosen day. If this week has no plan yet, opening the page makes one (decision 0022).
// Day totals already include the top-up. Every number comes from the API.
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { addDays, cap, foodStyle, grams, longDay, monday, rupees, short, today, weekday, weekText } from '../foods.js'

// One planning request per week at a time: React's dev mode runs effects twice, and two at once
// would both try to fill the same empty week.
const planning = {}
function generate(start) {
  planning[start] ??= apiSend('POST', '/menu/generate', { start, today: today() }).finally(() => {
    delete planning[start]
  })
  return planning[start]
}

// The main food, then the next protein or carb by weight. Vegetables are on the meal page.
function mainItems(meal) {
  const pick = (c) => meal.items.filter((i) => i.category === c).sort((a, b) => b.grams - a.grams)
  return [...pick('protein'), ...pick('carb')]
    .sort((a, b) => (b.name === meal.main_protein) - (a.name === meal.main_protein))
    .slice(0, 2)
    .map((i) => `${short(i.name)} ${grams(i.grams)}`)
    .join(', ')
}

const styleOf = (meal) => foodStyle(meal.main_protein)

function Day({ day, menu }) {
  const topUp = day.protein_g - day.meals.reduce((sum, m) => sum + m.protein_g, 0)
  return (
    <>
      {day.protein_short_g > 0 && (
        <p className="warning">
          {day.protein_short_g} g below your {menu.daily_protein_min} g protein minimum.
        </p>
      )}
      {day.meals.map((m) => (
        <Link
          key={m.meal_type}
          className="tile"
          style={styleOf(m)}
          to={`/plan/${day.date}/${m.meal_type}`}
        >
          <span>{m.name}</span>
          <b>{Math.round(m.protein_g)} g</b>
          <small>
            {cap(m.meal_type)}
            {m.locked && ', kept'}: {mainItems(m)}
          </small>
        </Link>
      ))}
      {day.bridges.length > 0 && (
        <div className="tile">
          <span>Top up</span>
          <b>{Math.round(topUp)} g</b>
          <small>
            {day.bridges.map((b, i) => (
              <span key={b.id}>
                {i > 0 && ', '}
                <Link to={`/kitchen/${b.id}?week=${day.date}`}>{short(b.name)}</Link> {grams(b.grams)}
              </span>
            ))}
          </small>
        </div>
      )}
    </>
  )
}

export default function Plan() {
  // The day is in the URL, so coming back from a meal shows the same day.
  const [params, setParams] = useSearchParams()
  const picked = params.get('day') || today()
  const start = monday(picked)
  const [menu, setMenu] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false) // planning a week
  const shown = useRef(start) // replies for a week I've left are dropped

  async function run(request) {
    const week = start
    setError(null)
    try {
      const m = await request()
      if (shown.current === week) setMenu(m)
    } catch (e) {
      if (shown.current === week) setError(e.message)
    } finally {
      if (shown.current === week) setBusy(false)
    }
  }

  useEffect(() => {
    shown.current = start
    setMenu(null)
    setBusy(false)
    run(async () => {
      const m = await apiGet(`/menu?start=${start}`)
      // This week has no plan: make one without being asked. Other weeks wait for a tap, so
      // browsing ahead doesn't use up dishes.
      if (m.days.length > 0 || start !== monday(today())) return m
      if (shown.current === start) setBusy(true)
      return generate(start)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start])

  // Replace, not push: Back should leave the page, not step through every day I looked at.
  const show = (day) => setParams({ day }, { replace: true })
  const date = picked < start ? start : picked // on Sunday, show Monday
  const day = menu?.days.find((d) => d.date === date)
  const over = addDays(start, 5) < today()
  const replan = () => {
    setBusy(true)
    run(() => generate(start))
  }

  return (
    <section>
      <p className="muted" style={{ margin: 0 }}>
        {longDay(date)}
      </p>
      {day ? (
        <>
          <h1>{Math.round(day.protein_g)} g protein</h1>
          <p className="muted" style={{ margin: '6px 0 0' }}>
            {Math.round(day.kcal)} of {menu.daily_kcal_max} kcal, {rupees(day.cost_inr)}
          </p>
          <div className="split" aria-hidden="true">
            {day.meals.map((m) => (
              <i
                key={m.meal_type}
                style={{ flex: m.protein_g, background: styleOf(m).background }}
              />
            ))}
            {day.bridges.length > 0 && (
              <i
                style={{
                  flex: day.protein_g - day.meals.reduce((s, m) => s + m.protein_g, 0),
                  background: 'var(--muted)',
                }}
              />
            )}
          </div>
        </>
      ) : (
        <h1 style={{ marginBottom: 20 }}>
          {error ? 'No plan to show' : !menu ? (busy ? 'Planning your week' : 'Loading') : 'Nothing planned'}
        </h1>
      )}

      <div className="week-nav">
        <button type="button" aria-label="Previous week" onClick={() => show(addDays(start, -7))}>
          ‹
        </button>
        <span>{weekText(start)}</span>
        <button type="button" aria-label="Next week" onClick={() => show(addDays(start, 7))}>
          ›
        </button>
      </div>
      <div className="week">
        {[0, 1, 2, 3, 4, 5].map((n) => {
          const d = addDays(start, n)
          const meals = menu?.days.find((x) => x.date === d)?.meals
          return (
            <button
              key={d}
              type="button"
              aria-pressed={d === date}
              aria-label={`${longDay(d)}${meals ? `: ${meals.map((m) => m.main_protein ?? m.name).join(', ')}` : ''}`}
              onClick={() => show(d)}
            >
              {(meals ?? [null, null, null]).map((m, i) => (
                <i key={i} style={{ background: m ? styleOf(m).background : 'var(--panel-2)' }} />
              ))}
              {weekday(d)}
            </button>
          )
        })}
      </div>

      {error && <p className="error pre">{error}</p>}
      {menu?.notes.map((n) => (
        <p key={n} className="card">
          {n}
        </p>
      ))}
      {menu?.rule_errors.length > 0 && (
        <div className="warning">
          Something changed since this week was planned. It now breaks:
          <ul>
            {menu.rule_errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </div>
      )}
      {day && <Day day={day} menu={menu} />}
      {menu && !day && (
        <p className="card">
          {over
            ? 'Nothing was planned for this day.'
            : 'A week plans itself when it starts. Tap "Plan this week" to do it now.'}
        </p>
      )}

      {menu && (
        <>
          {menu.days.length > 0 && (
            <div className="pair">
              <Link className="card" to={`/shop?week=${start}`}>
                Shopping
                <br />
                <span className="muted small">
                  {rupees(menu.cost_inr)} of {rupees(menu.weekly_budget_inr)}
                </span>
              </Link>
              <Link className="card" to={`/insights?week=${start}`}>
                Week in numbers
                <br />
                <span className="muted small">Foods, cost, misses</span>
              </Link>
            </div>
          )}
          {!over && (
            <button type="button" className="button" disabled={busy} onClick={replan}>
              {busy ? 'Planning…' : menu.days.length > 0 ? 'Replan the week' : 'Plan this week'}
            </button>
          )}
        </>
      )}
    </section>
  )
}
