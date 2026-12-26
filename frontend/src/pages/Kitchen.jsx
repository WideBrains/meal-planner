// Kitchen: what the planner can work with (decisions 0023, 0028): my foods, the dish book and the
// recipes I saved. Lists are small, so filtering (the recipe filters too) happens on the phone.
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { MEAL_TAGS, ROLES, cap, listName, short } from '../foods.js'
import { Choice, Icon, MEAL_COLOR, Macros, Segments } from '../ui.jsx'

const TABS = [
  ['foods', 'Foods'],
  ['dishes', 'Dishes'],
  ['recipes', 'Recipes'],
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
      className="search"
      placeholder={label}
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  )
}

const ANY_USE = [
  ['all', 'Any use'],
  ...ROLES.map(([v]) => [v, { base: 'Base', bridge: 'Top up', flavour: 'Flavour' }[v]]),
]

function FoodRows({ foods, all }) {
  return (
    <div className="group">
      {foods.map((r) => (
        <Link key={r.id} className="line" to={`/kitchen/${r.id}`}>
          <span>
            {listName(r, all)}
            <small>
              {r.protein_g} g protein in {r.kcal} kcal
              {r.warnings.length > 0 && ', check the values'}
            </small>
          </span>
          <span className="chev">
            <Icon name="chevron" size={16} />
          </span>
        </Link>
      ))}
    </div>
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
  const shown = (rows || []).filter(
    (r) =>
      r.name.toLowerCase().includes(q) &&
      (role === 'all' || r.role === role) &&
      (tag === 'all' || r.meal_tags.includes(tag)),
  )
  // Proteins first, on their own: they decide the plan, and they're the ones I look for.
  const proteins = shown.filter((r) => r.category === 'protein')
  const rest = shown.filter((r) => r.category !== 'protein')

  return (
    <>
      <Search value={query} onChange={setQuery} label="Search foods" />
      <div className="chip-row">
        <Choice label="Use" options={ANY_USE} value={role} onChange={setRole} />
        <Choice label="Meal" options={ANY_MEAL} value={tag} onChange={setTag} />
      </div>
      <Status rows={rows} error={error} />
      {rows && shown.length === 0 && <p className="card">No foods match.</p>}
      {proteins.length > 0 && (
        <>
          <h2>
            Protein<small>Per 100 g, raw or dry</small>
          </h2>
          <FoodRows foods={proteins} all={rows} />
        </>
      )}
      {rest.length > 0 && (
        <>
          <h2>
            {proteins.length > 0 ? (
              'Everything else'
            ) : (
              <>
                Foods<small>Per 100 g, raw or dry</small>
              </>
            )}
          </h2>
          <FoodRows foods={rest} all={rows} />
        </>
      )}
      {rows && (
        <p className="muted small">
          {shown.length} of {rows.length} foods shown.
        </p>
      )}
      <details className="fold">
        <summary>Import foods from a CSV file</summary>
        <p className="muted small">
          Same columns as data/ingredients_seed.csv. Foods are matched by name: existing ones are updated, new
          ones added. If one row is invalid, nothing is imported.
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

// Names only; how often a dish comes up is set on its own page (0028).
function Dishes() {
  const { rows, error } = useList('/dishes')
  const [query, setQuery] = useState('')
  const [removed, setRemoved] = useState(false)

  const q = query.trim().toLowerCase()
  const shown = (rows || []).filter(
    (d) =>
      (d.rating === 'never') === removed && `${d.name} ${d.ingredients.join(' ')}`.toLowerCase().includes(q),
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
      {shown.length > 0 && (
        <div className="group">
          {shown.map((d) => (
            <Link key={d.id} className="line" to={`/dishes/${d.id}`}>
              <span>{d.name}</span>
              {d.favourite && (
                <span className="chev" style={{ color: 'var(--accent)' }} aria-label="Liked">
                  <Icon name="heart" size={16} fill="currentColor" />
                </span>
              )}
              <span className="chev">
                <Icon name="chevron" size={16} />
              </span>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}

// Per serving. 0 = any. "At least" for protein, "at most" for the rest: what I chase and what I
// limit (0028).
const LIMITS = [
  ['protein_g', 'Protein, at least', [20, 30, 40], ' g', 'min', (n) => `${n} g+ protein`],
  ['kcal', 'Calories, at most', [300, 400, 500], '', 'max', (n) => `Under ${n} kcal`],
  ['carbs_g', 'Carbs, at most', [30, 50], ' g', 'max', (n) => `Under ${n} g carbs`],
  ['fat_g', 'Fat, at most', [10, 20], ' g', 'max', (n) => `Under ${n} g fat`],
]
const NO_FILTERS = { protein_g: 0, kcal: 0, carbs_g: 0, fat_g: 0, foods: [] }

function matches(r, f) {
  return (
    LIMITS.every(([k, , , , way]) => !f[k] || (way === 'min' ? r.totals[k] >= f[k] : r.totals[k] <= f[k])) &&
    f.foods.every((name) => r.foods.includes(name))
  )
}

function FilterSheet({ value, onChange, foods, count, onClose }) {
  const [query, setQuery] = useState('')
  const q = query.trim().toLowerCase()
  const offered = foods
    .filter((n) => !value.foods.includes(n) && short(n).toLowerCase().includes(q))
    .slice(0, 8)
  const set = (k, v) => onChange({ ...value, [k]: v })
  return (
    <>
      <div className="sheet-back" onClick={onClose} />
      <div className="sheet" role="dialog" aria-modal="true" aria-label="Filter recipes">
        <div className="split-head">
          <h1 style={{ fontSize: '1.5rem' }}>Filter recipes</h1>
          <button type="button" className="round small" aria-label="Close" onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
        <p className="muted" style={{ margin: '4px 0 0' }}>
          Per serving
        </p>
        {LIMITS.map(([k, label, steps, unit]) => (
          <div key={k}>
            <h3>{label}</h3>
            <Choice
              label={label}
              options={[[0, 'Any'], ...steps.map((n) => [n, `${n}${unit}`])]}
              value={value[k]}
              onChange={(v) => set(k, v)}
            />
          </div>
        ))}
        <h3>Has this food</h3>
        <input
          type="search"
          placeholder="Search a food"
          aria-label="Search a food"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="chips">
          {value.foods.map((n) => (
            <button
              key={n}
              type="button"
              className="chip"
              aria-pressed="true"
              onClick={() =>
                set(
                  'foods',
                  value.foods.filter((x) => x !== n),
                )
              }
            >
              {short(n)} <Icon name="close" size={14} width={2.5} />
            </button>
          ))}
          {offered.map((n) => (
            <button key={n} type="button" className="chip" onClick={() => set('foods', [...value.foods, n])}>
              {short(n)}
            </button>
          ))}
        </div>
        <div className="actions2">
          <button type="button" className="button" onClick={() => onChange(NO_FILTERS)}>
            Clear
          </button>
          <button type="button" className="button primary" onClick={onClose}>
            Show {count} {count === 1 ? 'recipe' : 'recipes'}
          </button>
        </div>
      </div>
    </>
  )
}

function Recipes() {
  const [tag, setTag] = useState('all')
  const [filters, setFilters] = useState(NO_FILTERS)
  const [open, setOpen] = useState(false)
  const { rows, error } = useList('/recipes')
  const shown = (rows || []).filter((r) => (tag === 'all' || r.meal_type === tag) && matches(r, filters))
  const foods = [...new Set((rows || []).flatMap((r) => r.foods))].sort()
  // The active filters as chips I can take off one by one.
  const active = [
    ...LIMITS.filter(([k]) => filters[k]).map(([k, , , , , chip]) => [
      k,
      chip(filters[k]),
      () => setFilters({ ...filters, [k]: 0 }),
    ]),
    ...filters.foods.map((n) => [
      n,
      `Has ${short(n).toLowerCase()}`,
      () => setFilters({ ...filters, foods: filters.foods.filter((x) => x !== n) }),
    ]),
  ]
  return (
    <>
      <div className="actions2">
        <Link className="button tone" style={{ '--c': 'var(--breakfast)' }} to="/solver">
          Build a meal
        </Link>
        <Link className="button tone" style={{ '--c': 'var(--snack)' }} to="/import">
          Paste a recipe
        </Link>
      </div>
      <div className="chip-row">
        <Choice label="Meal" options={ANY_MEAL} value={tag} onChange={setTag} />
      </div>
      <div className="chips">
        <button type="button" className="chip" onClick={() => setOpen(true)} style={{ color: 'var(--ink)' }}>
          <Icon name="filter" size={16} /> Filters
          {active.length > 0 && <span className="count">{active.length}</span>}
        </button>
        {active.map(([k, text, drop]) => (
          <button
            key={k}
            type="button"
            className="chip"
            aria-pressed="true"
            onClick={drop}
            aria-label={`Remove ${text}`}
          >
            {text} <Icon name="close" size={14} width={2.5} />
          </button>
        ))}
      </div>
      <Status rows={rows} error={error} />
      {rows && shown.length === 0 && (
        <p className="card">
          {rows.length === 0
            ? 'No recipes yet. Build a meal and save it.'
            : active.length > 0
              ? 'No recipes match these filters.'
              : `No ${tag} recipes yet.`}
        </p>
      )}
      {rows && shown.length > 0 && (active.length > 0 || tag !== 'all') && (
        <p className="muted small">
          {shown.length} {shown.length === 1 ? 'recipe matches' : 'recipes match'}
        </p>
      )}
      {shown.map((r) => (
        <Link
          key={r.id}
          className="card tone meal"
          style={{ '--c': MEAL_COLOR[r.meal_type] }}
          to={`/recipes/${r.id}`}
        >
          <div className="hero-head">
            <div>
              <p className="label">
                {cap(r.meal_type)}
                {r.prep_minutes > 0 && `, ${r.prep_minutes} min`}
              </p>
              <h2>{r.name}</h2>
            </div>
            <span className="heart" aria-hidden="true">
              <Icon name="chevron" />
            </span>
          </div>
          <Macros of={r.totals} />
        </Link>
      ))}
      {open && (
        <FilterSheet
          value={filters}
          onChange={setFilters}
          foods={foods}
          count={shown.length}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  )
}

export default function Kitchen() {
  // The tab is in the URL, so Back from a food or recipe returns to the right list.
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'foods'
  return (
    <section>
      <div className="split-head" style={{ marginBottom: 16 }}>
        <h1>Kitchen</h1>
        {tab === 'foods' && (
          <Link className="pill" to="/ingredients/new">
            <Icon name="plus" size={16} width={2.5} /> Add a food
          </Link>
        )}
      </div>
      <Segments
        label="Show"
        options={TABS}
        value={tab}
        onChange={(t) => setParams({ tab: t }, { replace: true })}
      />
      <div style={{ height: 12 }} />
      {tab === 'foods' && <Foods />}
      {tab === 'dishes' && <Dishes />}
      {tab === 'recipes' && <Recipes />}
    </section>
  )
}
