// Weekly menu: 7 days x 4 meals planned on the server under my rules (decision 0011).
// Every number here comes from the API; this page only shows them and sends lock/swap taps.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'

// Local date as YYYY-MM-DD (toISOString would give UTC, which is yesterday before 5:30 IST).
export function today() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function dayLabel(iso) {
  return new Date(`${iso}T00:00`).toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
}

export default function Menu() {
  const [start, setStart] = useState(today())
  const [menu, setMenu] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null) // which action is running: 'generate' or a slot key

  useEffect(() => {
    setError(null)
    setMenu(null)
    apiGet(`/menu?start=${start}`)
      .then(setMenu)
      .catch((e) => setError(e.message))
  }, [start])

  async function run(key, method, path, body) {
    setBusy(key)
    setError(null)
    try {
      setMenu(await apiSend(method, path, body))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(null)
    }
  }

  const slotBody = (day, meal) => ({ start, date: day.date, meal_type: meal.meal_type })

  return (
    <section>
      <div className="toolbar">
        <h1 className="page-title">Menu</h1>
        <Link className="button" to={`/shopping?start=${start}`}>
          Shopping list
        </Link>
        <Link className="button" to={`/insights?start=${start}`}>
          Insights
        </Link>
      </div>
      <div className="menu-controls">
        <label className="small muted">
          Week from{' '}
          <input type="date" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} />
        </label>
        <button
          type="button"
          className="button primary"
          disabled={busy !== null}
          onClick={() => run('generate', 'POST', '/menu/generate', { start })}
        >
          {busy === 'generate' ? 'Planning…' : menu?.days.length ? 'Regenerate' : 'Generate week'}
        </button>
      </div>
      {error && <p className="error pre">{error}</p>}
      {!error && !menu && <p>Loading…</p>}
      {menu && (
        <>
          <p className="muted small">
            Daily: ≥ {menu.daily_protein_min} g protein, ≤ {menu.daily_kcal_max} kcal · Week:
            ₹{menu.cost_inr} of ₹{menu.weekly_budget_inr}
            {menu.days.length > 0 && ' · locked meals stay when you regenerate'}
          </p>
          {menu.rule_errors.length > 0 && (
            <div className="warning">
              Recipes changed since this week was planned; it now breaks:
              <ul>
                {menu.rule_errors.map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            </div>
          )}
          {menu.days.length === 0 && (
            <p className="card">No menu for this week yet. Tap "Generate week".</p>
          )}
          {menu.days.map((day) => (
            <div key={day.date} className="card day">
              <div className="row-head">
                <strong>{dayLabel(day.date)}</strong>
                <span className="muted small">
                  {day.kcal} kcal · {day.protein_g} g P · ₹{day.cost_inr}
                </span>
              </div>
              <ul className="meals">
                {day.meals.map((m) => {
                  const key = `${day.date}-${m.meal_type}`
                  return (
                    <li key={key} className="meal">
                      <div className="meal-text">
                        <span className="badge">{m.meal_type}</span>{' '}
                        <Link to={`/recipes/${m.recipe_id}`}>{m.name}</Link>
                        <div className="muted small">
                          {m.kcal} kcal · {m.protein_g} g P · ₹{m.cost_inr}
                          {m.main_protein && ` · ${m.main_protein}`}
                          {!m.has_steps && ' · no steps yet'}
                        </div>
                      </div>
                      <button
                        type="button"
                        className={m.locked ? 'icon-btn active' : 'icon-btn'}
                        aria-label={m.locked ? 'Unlock' : 'Lock'}
                        disabled={busy !== null}
                        onClick={() =>
                          run(key, 'POST', '/menu/lock', { ...slotBody(day, m), locked: !m.locked })
                        }
                      >
                        {m.locked ? '🔒' : '🔓'}
                      </button>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label="Swap"
                        disabled={busy !== null || m.locked}
                        onClick={() => run(key, 'POST', '/menu/swap', slotBody(day, m))}
                      >
                        {busy === key ? '…' : '⇄'}
                      </button>
                    </li>
                  )
                })}
              </ul>
              {day.protein_short_g > 0 && (
                <p className="warning small">
                  Short {day.protein_short_g} g protein.{' '}
                  {day.bridge
                    ? `Add ${day.bridge.grams} g ${day.bridge.name} (+${day.bridge.protein_g} g P, ${day.bridge.kcal} kcal, ₹${day.bridge.cost_inr}).`
                    : day.bridge_note}
                </p>
              )}
            </div>
          ))}
        </>
      )}
    </section>
  )
}
