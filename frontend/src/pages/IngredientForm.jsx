// Add / edit one ingredient. One form for both: route /ingredients/new or /ingredients/:id.
// The kcal warning comes back from the API after saving (decision 0004): if there is one, the
// form stays open so I can fix the value or leave it; saving is never blocked by it.
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { CATEGORIES, MEAL_TAGS, ROLES } from './Ingredients.jsx'

const NUMBERS = [
  ['kcal', 'kcal'],
  ['protein_g', 'Protein (g)'],
  ['carbs_g', 'Carbs (g)'],
  ['fat_g', 'Fat (g)'],
  ['fibre_g', 'Fibre (g)'],
  ['price_inr_per_kg', 'Price (₹/kg)'],
]

const EMPTY = {
  name: '',
  role: 'base',
  category: '', // no default: a wrong guess would silently put it in the solver's wrong pool
  meal_tags: [],
  kcal: '',
  protein_g: '',
  carbs_g: '',
  fat_g: '',
  fibre_g: '',
  price_inr_per_kg: '',
  notes: '',
}

// Inputs hold strings while typing; the API gets numbers. Blank stays blank so the API's
// "valid number" error shows rather than silently saving 0.
function toBody(form) {
  const body = { ...form }
  for (const [k] of NUMBERS) body[k] = form[k] === '' ? null : Number(form[k])
  return body
}

export default function IngredientForm() {
  const { id } = useParams()
  const isNew = id === undefined
  const navigate = useNavigate()
  const [form, setForm] = useState(isNew ? EMPTY : null)
  const [warnings, setWarnings] = useState([])
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (isNew) return
    // No single-ingredient endpoint; the list is small, so find it there.
    apiGet('/ingredients')
      .then((rows) => {
        const ing = rows.find((r) => String(r.id) === id)
        if (!ing) throw new Error('Ingredient not found')
        setForm(Object.fromEntries(Object.keys(EMPTY).map((k) => [k, ing[k]])))
        setWarnings(ing.warnings)
      })
      .catch((e) => setError(e.message))
  }, [id, isNew])

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const toggleTag = (t) =>
    setForm({
      ...form,
      meal_tags: form.meal_tags.includes(t)
        ? form.meal_tags.filter((x) => x !== t)
        : [...form.meal_tags, t],
    })

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      const saved = isNew
        ? await apiSend('POST', '/ingredients', toBody(form))
        : await apiSend('PUT', `/ingredients/${id}`, toBody(form))
      if (saved.warnings.length === 0) {
        navigate('/ingredients')
        return
      }
      setWarnings(saved.warnings)
      // Saved with a warning: move a new item onto its edit URL so a fix is an update.
      if (isNew) navigate(`/ingredients/${saved.id}`, { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    if (!window.confirm(`Delete "${form.name}"? This cannot be undone.`)) return
    try {
      await apiSend('DELETE', `/ingredients/${id}`)
      navigate('/ingredients')
    } catch (err) {
      setError(err.message)
    }
  }

  if (form === null) return error ? <p className="error">{error}</p> : <p>Loading…</p>

  return (
    <form className="card form" onSubmit={save}>
      <h1>{isNew ? 'Add ingredient' : 'Edit ingredient'}</h1>

      {warnings.length > 0 && (
        <div className="warning">
          <strong>Saved with a warning:</strong>
          <ul>
            {warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      {error && <p className="error pre">{error}</p>}

      <label>
        Name
        <input value={form.name} onChange={set('name')} required maxLength={120} />
      </label>

      <label>
        Role
        <select value={form.role} onChange={set('role')}>
          {ROLES.map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
      </label>

      <label>
        Category
        <select value={form.category} onChange={set('category')} required>
          <option value="" disabled>
            Choose…
          </option>
          {CATEGORIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>

      <fieldset>
        <legend>Meal tags</legend>
        <div className="chips">
          {MEAL_TAGS.map((t) => (
            <button
              key={t}
              type="button"
              className={form.meal_tags.includes(t) ? 'chip active' : 'chip'}
              onClick={() => toggleTag(t)}
            >
              {t}
            </button>
          ))}
        </div>
      </fieldset>

      <p className="muted small">Per 100 g, raw/dry weight unless notes say otherwise.</p>
      <div className="grid2">
        {NUMBERS.map(([k, label]) => (
          <label key={k}>
            {label}
            <input
              type="number"
              inputMode="decimal"
              min="0"
              step="any"
              required
              value={form[k]}
              onChange={set(k)}
            />
          </label>
        ))}
      </div>

      <label>
        Notes
        <input value={form.notes} onChange={set('notes')} />
      </label>

      <div className="actions">
        <button className="button primary" disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button type="button" className="button" onClick={() => navigate('/ingredients')}>
          {warnings.length > 0 && !isNew ? 'Done' : 'Cancel'}
        </button>
        {!isNew && (
          <button type="button" className="button danger" onClick={remove}>
            Delete
          </button>
        )}
      </div>
    </form>
  )
}
