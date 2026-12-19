// Packaged-product judge (Phase 5, decisions 0013, 0014).
// 1. Optional label photo: shrunk on the phone with a canvas, sent as base64; the LLM's values
//    only pre-fill the form. 2. I confirm or fix every value. 3. The backend judges in code
//    (base / bridge / reject); the LLM's red flags and explanation sit under the verdict.
// 4. Save a base or bridge product as an ingredient (role = verdict).
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiSend } from '../api.js'
import { CATEGORIES, MEAL_TAGS, cap } from '../foods.js'
import { Back } from '../ui.jsx'

const NUMBERS = [
  ['kcal', 'kcal'],
  ['protein_g', 'Protein (g)'],
  ['carbs_g', 'Carbs (g)'],
  ['fat_g', 'Fat (g)'],
  ['fibre_g', 'Fibre (g)'],
  ['sugar_g', 'Total sugars (g)'],
  ['sodium_mg', 'Sodium (mg)'],
  ['sat_fat_g', 'Saturated fat (g)'],
]
const PACK = [
  ['serving_g', 'Serving (g)'],
  ['pack_g', 'Pack size (g)'],
  ['price_inr', 'Price (₹)'],
]
const NUMERIC = [...NUMBERS, ...PACK].map(([k]) => k)

const EMPTY = Object.fromEntries([
  ['name', ''],
  ['ingredients_text', ''],
  ...NUMERIC.map((k) => [k, '']),
])

// Same as LABEL_IMAGE_MAX_EDGE_PX in config.py: the API downscales larger images anyway.
const MAX_EDGE = 1568

// Photo -> base64 JPEG no larger than MAX_EDGE on its long side. A canvas does it without
// any library (decision 0014); phone photos drop from several MB to a few hundred KB.
async function shrinkPhoto(file) {
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, MAX_EDGE / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bitmap.width * scale)
  canvas.height = Math.round(bitmap.height * scale)
  canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', 0.85).split(',')[1]
}

// Strings while typing, numbers for the API. Blank fibre means "not on the label" = 0;
// any other blank is sent as null so the API's error names the missing field.
function toLabel(form) {
  const body = { ...form }
  for (const k of NUMERIC) body[k] = form[k] === '' ? (k === 'fibre_g' ? 0 : null) : Number(form[k])
  return body
}

const VERDICT_TEXT = {
  base: 'Good enough to build meals on',
  bridge: 'Good for topping up a day',
  reject: 'Leave it',
}

export default function Judge() {
  const navigate = useNavigate()
  const [form, setForm] = useState(EMPTY)
  const [result, setResult] = useState(null)
  const [category, setCategory] = useState('')
  const [tags, setTags] = useState(['snack'])
  const [busy, setBusy] = useState(null) // 'photo' | 'judge' | 'save' | null
  const [error, setError] = useState(null)
  const [photoNote, setPhotoNote] = useState(null)

  // Any edit makes the shown verdict stale, so it's cleared.
  const set = (k) => (e) => {
    setForm({ ...form, [k]: e.target.value })
    setResult(null)
  }

  async function readPhoto(e) {
    const file = e.target.files[0]
    e.target.value = '' // let the same file be picked again
    if (!file) return
    setBusy('photo')
    setError(null)
    setResult(null)
    try {
      const values = await apiSend('POST', '/products/read-label', {
        image_base64: await shrinkPhoto(file),
        media_type: 'image/jpeg',
      })
      const filled = { ...EMPTY }
      for (const k of Object.keys(EMPTY)) if (values[k] !== null) filled[k] = String(values[k])
      setForm(filled)
      const missing = Object.keys(EMPTY).filter((k) => values[k] === null)
      setPhotoNote(
        missing.length
          ? `Read from the photo. Not readable, fill in: ${missing.join(', ')}. Check every value.`
          : 'Read from the photo. Check every value against the label.',
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }

  async function judge(e) {
    e.preventDefault()
    setBusy('judge')
    setError(null)
    try {
      setResult(await apiSend('POST', '/products/judge', toLabel(form)))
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
      const saved = await apiSend('POST', '/products/save', {
        label: toLabel(form),
        category,
        meal_tags: tags,
      })
      navigate(`/products/${saved.id}`) // does it fit, and what does it replace?
    } catch (err) {
      setError(err.message)
      setBusy(null)
    }
  }

  const toggleTag = (t) => setTags(tags.includes(t) ? tags.filter((x) => x !== t) : [...tags, t])
  const j = result?.judgement
  const m = j?.metrics

  return (
    <>
      <form className="form" onSubmit={judge}>
        <div>
          <Back />
          <h1>Scan a label</h1>
        </div>

        <label className="button primary" style={{ alignSelf: 'flex-start' }}>
          {busy === 'photo' ? 'Reading label…' : 'Take a photo of the label'}
          <input
            type="file"
            accept="image/*"
            capture="environment"
            hidden
            disabled={busy !== null}
            onChange={readPhoto}
          />
        </label>
        {photoNote && <div className="warning small">{photoNote}</div>}

        <label>
          Name
          <input value={form.name} onChange={set('name')} required maxLength={120} />
        </label>

        <p className="muted small">Per 100 g, from the label's per 100 g column.</p>
        <div className="grid2">
          {NUMBERS.map(([k, label]) => (
            <label key={k}>
              {label}
              <input
                type="number"
                inputMode="decimal"
                min="0"
                step="any"
                required={k !== 'fibre_g'}
                placeholder={k === 'fibre_g' ? '0 if not listed' : ''}
                value={form[k]}
                onChange={set(k)}
              />
            </label>
          ))}
        </div>

        <div className="grid2">
          {PACK.map(([k, label]) => (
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
          Ingredient list
          <textarea rows={4} value={form.ingredients_text} onChange={set('ingredients_text')} />
        </label>

        {error && <p className="error pre small">{error}</p>}
        <div className="actions">
          <button className="button primary" disabled={busy !== null}>
            {busy === 'judge' ? 'Checking…' : 'Is it worth it?'}
          </button>
        </div>
      </form>

      {j && (
        <section className={`card verdict-${j.verdict}`} style={{ marginTop: 20 }}>
          <h1>{VERDICT_TEXT[j.verdict]}</h1>
          {j.gap && (
            <p>
              It closes a gap: {j.gap}
            </p>
          )}
          {j.reasons.length > 0 && (
            <>
              <p className="muted small">
                {j.verdict === 'reject' ? 'Why:' : 'Not for building meals on, because:'}
              </p>
              <ul className="small">
                {j.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </>
          )}
          <div className="metrics">
            <span>
              <b>{m.protein_per_100kcal} g</b> protein per 100 kcal
            </span>
            <span>
              <b>{m.cost_per_10g_protein === null ? '–' : `₹${m.cost_per_10g_protein}`}</b> per 10 g protein
            </span>
            <span>
              <b>{m.ingredient_count}</b> ingredients
            </span>
          </div>

          {result.notes ? (
            <>
              <p>{result.notes.explanation}</p>
              {result.notes.red_flags.length > 0 && (
                <>
                  <p className="muted small">Red flags in the ingredient list:</p>
                  <ul className="small">
                    {result.notes.red_flags.map((f) => (
                      <li key={f.term}>
                        <strong>{f.term}</strong>: {f.reason}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </>
          ) : (
            <p className="muted small">No explanation: {result.notes_error}</p>
          )}

          {j.verdict !== 'reject' && (
            <div className="form" style={{ marginTop: 12 }}>
              <label>
                Category
                <select value={category} onChange={(e) => setCategory(e.target.value)} required>
                  <option value="" disabled>
                    Choose…
                  </option>
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {cap(c)}
                    </option>
                  ))}
                </select>
              </label>
              <fieldset>
                <legend>Good for</legend>
                <div className="chips">
                  {MEAL_TAGS.map((t) => (
                    <button
                      key={t}
                      type="button"
                      className="chip"
                      aria-pressed={tags.includes(t)}
                      onClick={() => toggleTag(t)}
                    >
                      {cap(t)}
                    </button>
                  ))}
                </div>
              </fieldset>
              <div className="actions">
                <button
                  className="button primary"
                  disabled={busy !== null || category === ''}
                  onClick={save}
                >
                  {busy === 'save' ? 'Saving…' : 'Save and see if it fits'}
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </>
  )
}
