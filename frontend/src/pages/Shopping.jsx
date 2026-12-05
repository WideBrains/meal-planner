// Shopping list for one menu week: grams summed across the week and rounded up on the server
// (step from config), cost for the rounded amount, total vs weekly budget (decision 0011).
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api.js'
import { today } from './Menu.jsx'

export default function Shopping() {
  const [params] = useSearchParams()
  const start = params.get('start') || today()
  const [list, setList] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiGet(`/menu/shopping?start=${start}`)
      .then(setList)
      .catch((e) => setError(e.message))
  }, [start])

  return (
    <section>
      <Link to="/menu" className="muted small">
        ← Menu
      </Link>
      <h1 className="page-title">Shopping · week from {start}</h1>
      {error && <p className="error pre">{error}</p>}
      {!error && !list && <p>Loading…</p>}
      {list?.items.length === 0 && <p className="card">No menu for this week yet.</p>}
      {list?.items.length > 0 && (
        <div className="card">
          <table className="portions">
            <tbody>
              {list.items.map((i) => (
                <tr key={i.id}>
                  <td>
                    {i.name}
                    {i.bridge && <span className="badge">bridge</span>}
                    <div className="muted small">needs {i.grams_needed} g</div>
                  </td>
                  <td className="num">
                    <b>{i.grams_to_buy} g</b>
                  </td>
                  <td className="num">₹{i.cost_inr}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="metrics">
            <span>
              Total <b>₹{list.total_inr}</b> of ₹{list.weekly_budget_inr}
            </span>
          </div>
          {list.over_budget && (
            <p className="warning small">
              Over budget after rounding up to {list.step_g} g steps.
            </p>
          )}
          <p className="muted small">
            Raw/dry grams, rounded up to {list.step_g} g. Cost is for the rounded amount.
          </p>
        </div>
      )}
    </section>
  )
}
