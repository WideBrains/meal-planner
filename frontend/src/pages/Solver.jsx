// Try the solver: pick a meal type, get N feasible meals with exact grams, totals and cost.
// All numbers come from POST /solve (decisions 0005, 0006); this page only shows them.
// "Show others" sends every combo shown so far as `exclude`, the same parameter later phases
// use for recent history.
// Phase 3: "Generate recipe" on a candidate asks the backend for an LLM-written name and steps
// (POST /recipes/draft, nothing saved); "Save" stores it (POST /recipes) and opens it.
// The backend re-checks every number both times (decisions 0009, 0010).
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiSend } from '../api.js'
import { MEAL_TAGS } from './Ingredients.jsx'
import { RecipeView } from './RecipeDetail.jsx'

const OBJECTIVES = [
  ['volume', 'Most food (satiety)'],
  ['cost', 'Cheapest'],
  ['protein', 'Most protein'],
]

// Blank = use my settings for that meal type (the API fills it in and echoes it back).
const OVERRIDES = [
  ['kcal_max', 'kcal max'],
  ['protein_min', 'Protein min (g)'],
  ['fibre_min', 'Fibre min (g)'],
  ['carbs_max', 'Carbs max (g)'],
]

const comboKey = (c) => c.portions.map((p) => p.id).join('-')

// The candidate as the backend's recipe endpoints expect it: ids, grams and the totals shown.
const candidateBody = (mealType, c) => ({
  meal_type: mealType,
  items: c.portions.map((p) => ({ id: p.id, grams: p.grams })),
  totals: c.totals,
})

// Draft area under one candidate card: generate, then save or try again.
function RecipeDraft({ mealType, candidate }) {
  const navigate = useNavigate()
  const [draft, setDraft] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null) // 'generate' | 'save' | null

  async function generate() {
    setBusy('generate')
    setError(null)
    try {
      setDraft(await apiSend('POST', '/recipes/draft', candidateBody(mealType, candidate)))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }

  async function save() {
    setBusy('save')
    setError(null)
    try {
      const saved = await apiSend('POST', '/recipes', {
        ...candidateBody(mealType, candidate),
        name: draft.name,
        steps: draft.steps,
        prep_minutes: draft.prep_minutes,
      })
      navigate(`/recipes/${saved.id}`)
    } catch (err) {
      setError(err.message)
      setBusy(null)
    }
  }

  return (
    <div className="draft">
      {draft && (
        <RecipeView
          name={draft.name}
          mealType={draft.meal_type}
          prepMinutes={draft.prep_minutes}
          items={draft.portions}
          totals={draft.totals}
          steps={draft.steps}
          showNumbers={false}
        />
      )}
      {error && <p className="error pre small">{error}</p>}
      <div className="actions" style={{ marginTop: 8 }}>
        {draft && (
          <button className="button primary" disabled={busy !== null} onClick={save}>
            {busy === 'save' ? 'Saving…' : 'Save'}
          </button>
        )}
        <button className="button" disabled={busy !== null} onClick={generate}>
          {busy === 'generate' ? 'Writing recipe…' : draft ? 'Try again' : 'Generate recipe'}
        </button>
      </div>
    </div>
  )
}

export default function Solver() {
  const [mealType, setMealType] = useState('lunch')
  const [n, setN] = useState(5)
  const [objective, setObjective] = useState('volume')
  const [limits, setLimits] = useState({ kcal_max: '', protein_min: '', fibre_min: '', carbs_max: '' })
  const [shown, setShown] = useState([]) // ingredient-id lists already shown, for "Show others"
  const [result, setResult] = useState(null)
  const [solvedFor, setSolvedFor] = useState(null) // meal type of the shown result
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function run(exclude) {
    setBusy(true)
    setError(null)
    const body = { meal_type: mealType, n: Number(n), objective, exclude }
    for (const [k] of OVERRIDES) if (limits[k] !== '') body[k] = Number(limits[k])
    try {
      const res = await apiSend('POST', '/solve', body)
      setResult(res)
      setSolvedFor(mealType)
      setShown([...exclude, ...res.candidates.map((c) => c.portions.map((p) => p.id))])
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const rejected = result ? Object.entries(result.rejected) : []

  return (
    <section>
      <form
        className="card form"
        onSubmit={(e) => {
          e.preventDefault()
          run([])
        }}
      >
        <h1>Solver</h1>
        <div className="chips">
          {MEAL_TAGS.map((t) => (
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
        <div className="grid2">
          <label>
            Objective
            <select value={objective} onChange={(e) => setObjective(e.target.value)}>
              {OBJECTIVES.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            How many
            <input type="number" inputMode="numeric" min="1" max="20" value={n} onChange={(e) => setN(e.target.value)} />
          </label>
          {OVERRIDES.map(([k, label]) => (
            <label key={k}>
              {label}
              <input
                type="number"
                inputMode="decimal"
                min="0"
                step="any"
                placeholder={k === 'kcal_max' || k === 'protein_min' ? 'settings' : 'none'}
                value={limits[k]}
                onChange={(e) => setLimits({ ...limits, [k]: e.target.value })}
              />
            </label>
          ))}
        </div>
        <div className="actions">
          <button className="button primary" disabled={busy}>
            {busy ? 'Solving…' : 'Solve'}
          </button>
          {result && (
            <button type="button" className="button" disabled={busy} onClick={() => run(shown)}>
              Show others
            </button>
          )}
        </div>
        {error && <p className="error pre">{error}</p>}
      </form>

      {result && (
        <>
          <p className="muted small">
            Limits: ≤ {result.limits.kcal_max} kcal, ≥ {result.limits.protein_min} g protein
            {result.limits.fibre_min !== null && `, ≥ ${result.limits.fibre_min} g fibre`}
            {result.limits.carbs_max !== null && `, ≤ ${result.limits.carbs_max} g carbs`}
            <br />
            Tried {result.tried} combos, {result.candidates.length} fit
            {rejected.length > 0 && ` · misses: ${rejected.map(([k, v]) => `${k} ×${v}`).join(', ')}`}
          </p>
          {result.candidates.length === 0 && (
            <p className="card">No combination fit. Loosen a limit or add ingredients for this meal.</p>
          )}
          <ul className="list">
            {result.candidates.map((c) => (
              <li key={comboKey(c)} className="row">
                <table className="portions">
                  <tbody>
                    {c.portions.map((p) => (
                      <tr key={p.id}>
                        <td>{p.name}</td>
                        <td className="num">
                          <b>{p.grams} g</b>
                        </td>
                        <td className="num muted small">{p.protein_g} g P</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="metrics">
                  <span>
                    <b>{c.totals.kcal}</b> kcal
                  </span>
                  <span>
                    <b>{c.totals.protein_g}</b> g P
                  </span>
                  <span>
                    <b>₹{c.totals.cost_inr}</b>
                  </span>
                  <span>{c.totals.grams} g</span>
                </div>
                <div className="muted small">
                  carbs {c.totals.carbs_g} g · fat {c.totals.fat_g} g · fibre {c.totals.fibre_g} g ·
                  raw/dry grams
                </div>
                <RecipeDraft mealType={solvedFor} candidate={c} />
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
