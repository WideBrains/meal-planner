// Shop: the week's list, grouped the way a shop is and ticked off as I go (decision 0023).
// Amounts and cost come from the API, rounded up there (decision 0011). Ticks are only a note to
// myself, so they stay on this phone.
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api.js'
import { foodStyle, grams, listName, markColor, monday, rupees, today, weekText } from '../foods.js'

const GROUPS = [
  ['protein', 'Protein'],
  ['vegetable', 'Vegetables and fruit'],
  ['carb', 'Grains and carbs'],
  ['fat', 'Fats and nuts'],
  ['other', 'Everything else'],
]
const PREFIX = 'shop-'

function loadTicks(start) {
  try {
    return JSON.parse(localStorage.getItem(PREFIX + start)) || {}
  } catch {
    return {}
  }
}

export default function Shop() {
  const [params] = useSearchParams()
  const start = monday(params.get('week') || today())
  const [list, setList] = useState(null)
  const [error, setError] = useState(null)
  const [ticks, setTicks] = useState({}) // { food id: grams when ticked }

  useEffect(() => {
    setList(null)
    setError(null)
    setTicks(loadTicks(start))
    apiGet(`/menu/shopping?start=${start}`)
      .then(setList)
      .catch((e) => setError(e.message))
  }, [start])

  // The amount is stored so that a tick only counts while it covers what the plan now needs.
  const done = (i) => ticks[i.id] >= i.grams_to_buy
  function toggle(i) {
    const next = { ...ticks }
    if (done(i)) delete next[i.id]
    else next[i.id] = i.grams_to_buy
    setTicks(next)
    localStorage.setItem(PREFIX + start, JSON.stringify(next))
  }

  if (!list) return error ? <p className="error pre">{error}</p> : <p>Loading…</p>
  const left = list.items.filter((i) => !done(i)).length
  const spare = list.weekly_budget_inr - list.total_inr

  return (
    <section>
      <p className="muted" style={{ margin: 0 }}>
        {weekText(start)}
      </p>
      <h1>{list.items.length === 0 ? 'Nothing to buy yet' : left === 0 ? 'All done' : `${left} to buy`}</h1>
      {list.items.length === 0 ? (
        <p className="card" style={{ marginTop: 16 }}>
          This week has no plan. <Link to={`/?day=${start}`}>Plan it first</Link>.
        </p>
      ) : (
        <>
          <p className="muted" style={{ margin: '6px 0 0' }}>
            {rupees(list.total_inr)} of {rupees(list.weekly_budget_inr)},{' '}
            {spare >= 0 ? `${rupees(spare)} left` : `${rupees(-spare)} over`}
          </p>
          <div className="split" aria-hidden="true">
            {list.items
              .filter((i) => i.category === 'protein')
              .map((i) => (
                <i key={i.id} style={{ flex: i.cost_inr, background: foodStyle(i.name).background }} />
              ))}
            <i
              style={{
                flex: list.items.reduce((s, i) => s + (i.category === 'protein' ? 0 : i.cost_inr), 0),
                background: 'var(--muted)',
              }}
            />
            {spare > 0 && <i style={{ flex: spare, background: 'var(--panel)' }} />}
          </div>
          {list.over_budget && (
            <p className="warning">Over budget once amounts are rounded up to {list.step_g} g.</p>
          )}
          {GROUPS.map(([category, title]) => {
            const items = list.items.filter((i) => i.category === category)
            if (items.length === 0) return null
            return (
              <div key={category}>
                <h2>{title}</h2>
                {items.map((i) => (
                  <div key={i.id} className="shop-row">
                    <button
                      type="button"
                      role="checkbox"
                      aria-checked={done(i)}
                      className="line"
                      onClick={() => toggle(i)}
                    >
                      <i
                        className="tick"
                        style={
                          i.category === 'protein'
                            ? foodStyle(i.name)
                            : { background: markColor(i) }
                        }
                      >
                        {done(i) && '✓'}
                      </i>
                      <span>
                        {listName(i, list.items)}
                        <small>
                          {grams(i.grams_needed)} needed{i.bridge && ', for topping up'}
                        </small>
                      </span>
                      <span>{grams(i.grams_to_buy)}</span>
                      <span className="muted">{rupees(i.cost_inr)}</span>
                    </button>
                    <Link className="more" to={`/kitchen/${i.id}?week=${start}`} aria-label={`About ${i.name}`}>
                      ›
                    </Link>
                  </div>
                ))}
              </div>
            )
          })}
          <p className="muted small">
            Raw or dry weight, rounded up to {list.step_g} g. Cost is for the rounded amount.
          </p>
        </>
      )}
    </section>
  )
}
