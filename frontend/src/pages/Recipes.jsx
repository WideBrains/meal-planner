// Recipe library: saved recipes, newest first, filtered by meal type on the server.
// Numbers shown are the snapshot taken when each recipe was saved (decision 0008).
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet } from '../api.js'
import { MEAL_TAGS } from './Ingredients.jsx'

export default function Recipes() {
  const [mealType, setMealType] = useState('all')
  const [rows, setRows] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    setError(null)
    apiGet(mealType === 'all' ? '/recipes' : `/recipes?meal_type=${mealType}`)
      .then(setRows)
      .catch((e) => setError(e.message))
  }, [mealType])

  return (
    <section>
      <div className="toolbar">
        <h1 className="page-title">Recipes</h1>
        <Link className="button" to="/import">
          Import from link
        </Link>
      </div>
      <div className="chips">
        {['all', ...MEAL_TAGS].map((t) => (
          <button
            key={t}
            type="button"
            className={mealType === t ? 'chip active' : 'chip'}
            onClick={() => setMealType(t)}
          >
            {t}
          </button>
        ))}
      </div>
      {error && <p className="error pre">{error}</p>}
      {!error && rows === null && <p>Loading…</p>}
      {rows?.length === 0 && mealType !== 'all' && (
        <p className="card">No {mealType} recipes saved yet.</p>
      )}
      {rows?.length === 0 && mealType === 'all' && (
        <p className="card">
          No recipes yet. On the <Link to="/solver">Solver</Link> tab, tap "Generate recipe" on a
          candidate and save it.
        </p>
      )}
      <ul className="list">
        {rows?.map((r) => (
          <li key={r.id}>
            <Link className="row" to={`/recipes/${r.id}`}>
              <div className="row-head">
                <strong>{r.name}</strong>
                <span className="badge">{r.meal_type}</span>
              </div>
              <div className="metrics">
                <span>
                  <b>{r.totals.kcal}</b> kcal
                </span>
                <span>
                  <b>{r.totals.protein_g}</b> g P
                </span>
                <span>
                  <b>₹{r.totals.cost_inr}</b>
                </span>
                <span>{r.prep_minutes} min</span>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
