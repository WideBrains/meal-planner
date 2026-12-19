// Kitchen: what the planner can work with (decision 0023): my foods, the dish book and the recipes
// I saved. Lists are small, so filtering happens on the phone.
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { MEAL_TAGS, ROLES, cap, listName, markColor, rupees } from '../foods.js'
import { Choice, DishCard } from '../ui.jsx'

const TABS = [
  ['foods', 'Foods'],
  ['dishes', 'Dishes'],
  ['recipes', 'My recipes'],
]
const ANY_MEAL = [['all', 'Any meal'], ...MEAL_TAGS.map((t) => [t, cap(t)])]

// Loads one list; `reload` is for after an import.
function useList(path) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState(null)
  const reload = () =>
    apiGet(path)
      .then(setRows)
      .catch((e) => setError(e.message))
  useEffect(() => {
    reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path])
  return { rows, setRows, error, setError, reload }
}

const Status = ({ rows, error }) =>
  error ? <p className="error pre">{error}</p> : rows === null ? <p>Loading…</p> : null

function Search({ value, onChange, label }) {
  return (
    <input
      type="search"
      placeholder={label}
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  )
}

function Foods() {
  const { rows, error, reload } = useList('/ingredients')
  const [query, setQuery] = useState('')
  const [role, setRole] = useState('all')
  const [tag, setTag] = useState('all')
  const [importMsg, setImportMsg] = useState(null)

  async function importCsv(e) {
    const file = e.target.files[0]
    e.target.value = '' // let the same file be picked again after fixing it
    if (!file) return
    setImportMsg(null)
    try {
      const res = await apiSend('POST', '/ingredients/import', await file.text(), 'text/csv')
      const warn = res.warnings.map((w) => `${w.name}: ${w.warnings.join('; ')}`)
      setImportMsg({
        ok: true,
        text: [`Imported: ${res.inserted} new, ${res.updated} updated.`, ...warn].join('\n'),
      })
      reload()
    } catch (err) {
      setImportMsg({ ok: false, text: `Nothing imported.\n${err.message}` })
    }
  }

  const q = query.trim().toLowerCase()
  // Proteins first: they decide the plan, and they're the ones I look for.
  const shown = (rows || [])
    .filter(
      (r) =>
        r.name.toLowerCase().includes(q) &&
        (role === 'all' || r.role === role) &&
        (tag === 'all' || r.meal_tags.includes(tag)),
    )
    .sort((a, b) => (b.category === 'protein') - (a.category === 'protein'))

  return (
    <>
      <Search value={query} onChange={setQuery} label="Search foods" />
      <div className="grid2" style={{ margin: '8px 0 12px' }}>
        <select aria-label="Use" value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="all">Any use</option>
          {ROLES.map(([v, text]) => (
            <option key={v} value={v}>
              {text}
            </option>
          ))}
        </select>
        <select aria-label="Meal" value={tag} onChange={(e) => setTag(e.target.value)}>
          {ANY_MEAL.map(([v, text]) => (
            <option key={v} value={v}>
              {text}
            </option>
          ))}
        </select>
      </div>
      <Status rows={rows} error={error} />
      {rows && shown.length === 0 && <p className="card">No foods match.</p>}
      {shown.map((r) => (
        <Link key={r.id} className="line" to={`/kitchen/${r.id}`}>
          <i className="mark" style={{ background: markColor(r) }} />
          <span>
            {listName(r, rows)}
            <small>
              {r.protein_g} g protein in {r.kcal} kcal
              {r.warnings.length > 0 && ', check the values'}
            </small>
          </span>
          <span className="muted">{rupees(r.price_inr_per_kg)}/kg</span>
        </Link>
      ))}
      {rows && <p className="muted small">{shown.length} of {rows.length} foods, values per 100 g.</p>}
      <details className="fold">
        <summary>Import foods from a CSV file</summary>
        <p className="muted small">
          Same columns as data/ingredients_seed.csv. Foods are matched by name: existing ones are
          updated, new ones added. If one row is invalid, nothing is imported.
        </p>
        <label className="button">
          Choose a file
          <input type="file" accept=".csv,text/csv" onChange={importCsv} hidden />
        </label>
        {importMsg && <p className={importMsg.ok ? 'pre' : 'pre error'}>{importMsg.text}</p>}
      </details>
    </>
  )
}

function Dishes() {
  const { rows, setRows, error, setError } = useList('/dishes')
  const [query, setQuery] = useState('')
  const [removed, setRemoved] = useState(false)

  async function rate(dish, rating) {
    try {
      await apiSend('PUT', `/dishes/${dish.id}/rating`, { rating })
      setRows((all) => all.map((d) => (d.id === dish.id ? { ...d, rating } : d)))
    } catch (e) {
      setError(e.message)
    }
  }

  const q = query.trim().toLowerCase()
  const shown = (rows || []).filter(
    (d) =>
      (d.rating === 'never') === removed &&
      `${d.name} ${d.ingredients.join(' ')}`.toLowerCase().includes(q),
  )
  return (
    <>
      <Search value={query} onChange={setQuery} label="Search dishes or foods" />
      <Choice
        label="Which dishes"
        options={[
          [false, 'In the mix'],
          [true, 'Removed'],
        ]}
        value={removed}
        onChange={setRemoved}
      />
      <Status rows={rows} error={error} />
      {rows && shown.length === 0 && (
        <p className="card">{removed && !q ? 'You have not removed any dishes.' : 'No dishes match.'}</p>
      )}
      {shown.map((d) => (
        <DishCard key={d.id} dish={d} onRate={rate} />
      ))}
    </>
  )
}

function Recipes() {
  const [tag, setTag] = useState('all')
  const { rows, error } = useList('/recipes')
  const shown = (rows || []).filter((r) => tag === 'all' || r.meal_type === tag)
  return (
    <>
      <div className="actions2">
        <Link className="button" to="/solver">
          Build a meal
        </Link>
        <Link className="button" to="/import">
          Paste a recipe
        </Link>
      </div>
      <Choice label="Meal" options={ANY_MEAL} value={tag} onChange={setTag} />
      <Status rows={rows} error={error} />
      {rows && shown.length === 0 && (
        <p className="card">
          {rows.length === 0 ? 'No recipes yet. Build a meal and save it.' : `No ${tag} recipes yet.`}
        </p>
      )}
      {shown.map((r) => (
        <Link key={r.id} className="line" to={`/recipes/${r.id}`}>
          <span>
            {r.name}
            <small>
              {cap(r.meal_type)}, {Math.round(r.totals.kcal)} kcal, {rupees(r.totals.cost_inr)}
            </small>
          </span>
          <span>{Math.round(r.totals.protein_g)} g</span>
        </Link>
      ))}
    </>
  )
}

export default function Kitchen() {
  // The tab is in the URL, so Back from a food or recipe returns to the right list.
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'foods'
  return (
    <section>
      <h1>Kitchen</h1>
      <Choice
        label="Show"
        options={TABS}
        value={tab}
        onChange={(t) => setParams({ tab: t }, { replace: true })}
      />
      {tab === 'foods' && <Foods />}
      {tab === 'dishes' && <Dishes />}
      {tab === 'recipes' && <Recipes />}
    </section>
  )
}
