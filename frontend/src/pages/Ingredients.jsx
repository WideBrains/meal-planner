// Ingredient list: search, role and meal-tag filters, computed columns from the API, CSV import.
// Filtering happens on the phone: the whole list is ~50 rows, so a query per keystroke is waste.
// Computed values (P/100 kcal, ₹/10 g P, warnings) come from the backend (decision 0004).
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'

export const ROLES = ['base', 'bridge', 'flavour']
export const MEAL_TAGS = ['breakfast', 'lunch', 'dinner', 'snack']
// What the solver's generator samples by (decision 0007). Same list as CATEGORIES in config.py.
export const CATEGORIES = ['protein', 'carb', 'vegetable', 'fat', 'other']

function Chips({ options, value, onChange }) {
  return (
    <div className="chips">
      {['all', ...options].map((o) => (
        <button
          key={o}
          type="button"
          className={value === o ? 'chip active' : 'chip'}
          onClick={() => onChange(o)}
        >
          {o}
        </button>
      ))}
    </div>
  )
}

const fmt = (v, suffix = '') => (v === null ? '–' : `${v}${suffix}`)

export default function Ingredients() {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState(null)
  const [query, setQuery] = useState('')
  const [role, setRole] = useState('all')
  const [tag, setTag] = useState('all')
  const [importMsg, setImportMsg] = useState(null)

  const load = () =>
    apiGet('/ingredients')
      .then(setRows)
      .catch((e) => setError(e.message))

  useEffect(() => {
    load()
  }, [])

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (rows || []).filter(
      (r) =>
        (!q || r.name.toLowerCase().includes(q)) &&
        (role === 'all' || r.role === role) &&
        (tag === 'all' || r.meal_tags.includes(tag)),
    )
  }, [rows, query, role, tag])

  async function importCsv(e) {
    const file = e.target.files[0]
    e.target.value = '' // let the same file be picked again after fixing it
    if (!file) return
    setImportMsg(null)
    try {
      const res = await apiSend('POST', '/ingredients/import', await file.text(), 'text/csv')
      const warn = res.warnings.map((w) => `⚠ ${w.name}: ${w.warnings.join('; ')}`)
      setImportMsg({
        ok: true,
        text: [`Imported: ${res.inserted} new, ${res.updated} updated.`, ...warn].join('\n'),
      })
      load()
    } catch (err) {
      setImportMsg({ ok: false, text: `Nothing imported.\n${err.message}` })
    }
  }

  if (error) return <p className="error">Could not load ingredients: {error}</p>
  if (rows === null) return <p>Loading…</p>

  return (
    <section>
      <div className="toolbar">
        <input
          type="search"
          placeholder="Search ingredients"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <Link className="button primary" to="/ingredients/new">
          + Add
        </Link>
      </div>
      <Chips options={ROLES} value={role} onChange={setRole} />
      <Chips options={MEAL_TAGS} value={tag} onChange={setTag} />

      <p className="muted small">
        {shown.length} of {rows.length} · values per 100 g
      </p>

      <ul className="list">
        {shown.map((r) => (
          <li key={r.id}>
            <Link to={`/ingredients/${r.id}`} className="row">
              <div className="row-head">
                <strong>{r.name}</strong>
                {r.warnings.length > 0 && (
                  <span className="warn-badge" title={r.warnings.join('\n')}>
                    ⚠
                  </span>
                )}
                <span className="badge">{r.category}</span>
                <span className="badge">{r.role}</span>
              </div>
              <div className="muted small">
                {r.kcal} kcal · {r.protein_g} g P · ₹{r.price_inr_per_kg}/kg
                {r.meal_tags.length > 0 && ` · ${r.meal_tags.join(', ')}`}
              </div>
              <div className="metrics">
                <span>
                  <b>{fmt(r.protein_per_100kcal, ' g')}</b> P / 100 kcal
                </span>
                <span>
                  <b>{r.cost_per_10g_protein === null ? '–' : `₹${r.cost_per_10g_protein}`}</b> / 10
                  g P
                </span>
              </div>
            </Link>
          </li>
        ))}
      </ul>

      <div className="card import">
        <label className="button">
          Import CSV
          <input type="file" accept=".csv,text/csv" onChange={importCsv} hidden />
        </label>
        <p className="muted small">
          Same columns as data/ingredients_seed.csv. Rows are matched by name: existing ones are
          updated, new ones added. One invalid row and nothing is imported.
        </p>
        {importMsg && <p className={importMsg.ok ? 'pre' : 'pre error'}>{importMsg.text}</p>}
      </div>
    </section>
  )
}
