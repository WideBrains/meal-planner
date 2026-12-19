// Build a meal with the solver: pick a meal type, get N feasible meals with exact grams, totals and cost.
// All numbers come from POST /solve (decisions 0005, 0006); this page only shows them.
// "Show others" sends every combo shown so far as `exclude`, the same parameter later phases
// use for recent history.
// Phase 3: "Generate recipe" on a candidate asks the backend for an LLM-written name and steps
// (POST /recipes/draft, nothing saved); "Save" stores it (POST /recipes) and opens it.
// The backend re-checks every number both times (decisions 0009, 0010).
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiSend } from '../api.js'
import { MEAL_TAGS, cap, grams, markColor, rupees, short } from '../foods.js'
import { Back, Bar, Choice } from '../ui.jsx'
import { Steps } from './RecipeDetail.jsx'

const OBJECTIVES = [
  ['volume', 'Most filling'],
  ['cost', 'Cheapest'],
  ['protein', 'Most protein'],
]

// Blank kcal = this meal's usual share of my day, blank protein = no floor (decision 0021);
// the API fills them in and echoes them back.
const OVERRIDES = [
  ['kcal_max', 'Most kcal'],
  ['protein_min', 'Least protein (g)'],
  ['fibre_min', 'Least fibre (g)'],
  ['carbs_max', 'Most carbs (g)'],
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
        <>
          <h2>{draft.name}</h2>
          {draft.prep_minutes > 0 && <p className="muted small">{draft.prep_minutes} min</p>}
          <Steps steps={draft.steps} />
        </>
      )}
      {error && <p className="error pre small">{error}</p>}
      <div className="actions" style={{ marginTop: 8 }}>
        {draft && (
          <button className="button primary" disabled={busy !== null} onClick={save}>
            {busy === 'save' ? 'Saving…' : 'Save'}
          </button>
        )}
        <button className="button" disabled={busy !== null} onClick={generate}>
          {busy === 'generate' ? 'Writing recipe…' : draft ? 'Try again' : 'Write a recipe'}
        </button>
      </div>
    </div>
  )
}

export default function Solver() {
  const [mealType, setMealType] = useState('lunch')
  const [n, setN] = useState(5)
  const [objective, setObjective] = useState('protein')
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
        className="form"
        onSubmit={(e) => {
          e.preventDefault()
          run([])
        }}
      >
        <div>
          <Back />
          <h1>Build a meal</h1>
        </div>
        <Choice
          label="Meal"
          options={MEAL_TAGS.map((t) => [t, cap(t)])}
          value={mealType}
          onChange={setMealType}
        />
        <div className="grid2">
          <label>
            Aim for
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
                placeholder={k === 'kcal_max' ? 'usual share' : 'none'}
                value={limits[k]}
                onChange={(e) => setLimits({ ...limits, [k]: e.target.value })}
              />
            </label>
          ))}
        </div>
        <div className="actions">
          <button className="button primary" disabled={busy}>
            {busy ? 'Finding…' : 'Find meals'}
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
            Up to {result.limits.kcal_max} kcal
            {result.limits.protein_min > 0 && `, at least ${result.limits.protein_min} g protein`}
            {result.limits.fibre_min !== null && `, at least ${result.limits.fibre_min} g fibre`}
            {result.limits.carbs_max !== null && `, up to ${result.limits.carbs_max} g carbs`}
            <br />
            {result.candidates.length} of {result.tried} combinations fit
            {rejected.length > 0 && `. Most missed: ${rejected.map(([k, v]) => `${k} (${v})`).join(', ')}`}
          </p>
          {result.candidates.length === 0 && (
            <p className="card">Nothing fits. Loosen a limit, or add foods for this meal.</p>
          )}
          <ul className="list">
            {result.candidates.map((c) => (
              <li key={comboKey(c)} className="row">
                {c.portions.map((p) => (
                  <Bar
                    key={p.id}
                    name={short(p.name)}
                    share={p.grams / Math.max(...c.portions.map((x) => x.grams))}
                    color={p.category === 'protein' ? markColor(p) : undefined}
                  >
                    {grams(p.grams)}
                  </Bar>
                ))}
                <div className="metrics">
                  <span>
                    <b>{c.totals.kcal}</b> kcal
                  </span>
                  <span>
                    <b>{c.totals.protein_g} g</b> protein
                  </span>
                  <span>
                    <b>{rupees(c.totals.cost_inr)}</b>
                  </span>
                  <span>
                    <b>{c.totals.grams} g</b> of food
                  </span>
                </div>
                <div className="muted small">
                  Carbs {c.totals.carbs_g} g, fat {c.totals.fat_g} g, fibre {c.totals.fibre_g} g. Raw or
                  dry weight.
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
