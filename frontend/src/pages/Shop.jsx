// Shop: the week's checklist, grouped the way a shop is (decision 0023). Amounts come from the API,
// rounded up there (decision 0011). No prices, unless the week is over budget (decision 0025).
// Ticks are only a note to myself, so they stay on this phone. This week or next: Plan no longer
// links here, so the week is picked on the page (0028).
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api.js'
import { addDays, listName, monday, rupees, today, weekText } from '../foods.js'
import { Choice, Icon } from '../ui.jsx'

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
  const [params, setParams] = useSearchParams()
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

  const thisWeek = monday(today())
  const weeks = (
    <Choice
      label="Week"
      options={[
        [thisWeek, 'This week'],
        [addDays(thisWeek, 7), 'Next week'],
      ]}
      value={start}
      onChange={(w) => setParams({ week: w }, { replace: true })}
    />
  )
  if (!list) return error ? <p className="error pre">{error}</p> : <p>Loading…</p>
  const left = list.items.filter((i) => !done(i)).length

  return (
    <section>
      <h1 className="page-title">
        {list.items.length === 0 ? 'Nothing to buy yet' : left === 0 ? 'All done' : `${left} to buy`}
      </h1>
      <p>{weekText(start)}</p>
      {weeks}
      {list.items.length === 0 ? (
        <p className="card" style={{ marginTop: 16 }}>
          This week has no plan. <Link to={`/?day=${start}`}>Plan it first</Link>.
        </p>
      ) : (
        <>
          {list.over_budget && (
            <p className="warning">
              This list costs {rupees(list.total_inr)}, which is{' '}
              {rupees(list.total_inr - list.weekly_budget_inr)} over the week's budget.
            </p>
          )}
          {GROUPS.map(([category, title]) => {
            const items = list.items.filter((i) => i.category === category)
            if (items.length === 0) return null
            return (
              <div key={category}>
                <h2>{title}</h2>
                <div className="group">
                  {items.map((i) => (
                    <div key={i.id} className="shop-row">
                      <button
                        type="button"
                        role="checkbox"
                        aria-checked={done(i)}
                        className="line"
                        onClick={() => toggle(i)}
                      >
                        <i className="tick">{done(i) && <Icon name="check" size={15} width={3} />}</i>
                        <span>{listName(i, list.items)}</span>
                        <b>{i.amount_to_buy}</b>
                      </button>
                      <Link
                        className="more"
                        to={`/kitchen/${i.id}?week=${start}`}
                        aria-label={`About ${i.name}`}
                      >
                        <Icon name="chevron" size={16} />
                      </Link>
                    </div>
                  ))}
                </div>
              </div>
            )
          })}
          <p className="muted small">Raw or dry weight, rounded up to {list.step_g} g.</p>
        </>
      )}
    </section>
  )
}
