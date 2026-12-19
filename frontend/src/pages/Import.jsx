// Recipe import (Phase 6, decisions 0015-0017).
// 1. Paste a blog or YouTube link, or the recipe text (Instagram: paste the caption).
// 2. The backend lists the ingredient lines, matched to my ingredients, grams converted in code.
//    I confirm uncertain matches, pick or ignore unknown ones (each choice is remembered), and
//    can type grams where the conversion had none.
// 3. Check: macros and cost per serving, whether my day can absorb one serving (decision 0021), tweaks
//    if it can't.
// State is kept in sessionStorage so "Add this food" and back doesn't lose the import.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { Back } from '../ui.jsx'

const STORE = 'import-state'

const STATUS_TEXT = {
  matched: 'matched',
  confirm: 'is this right?',
  unknown: 'not in your kitchen',
  ignored: 'ignored',
}

function loadState() {
  try {
    return JSON.parse(sessionStorage.getItem(STORE)) || {}
  } catch {
    return {}
  }
}

export default function Import() {
  const saved = loadState()
  const [source, setSource] = useState(saved.source || '')
  const [found, setFound] = useState(saved.found || null) // ImportOut minus lines
  const [lines, setLines] = useState(saved.lines || [])
  const [servings, setServings] = useState(saved.servings || '1')
  const [check, setCheck] = useState(null)
  const [ingredients, setIngredients] = useState([])
  const [busy, setBusy] = useState(null) // 'extract' | 'check' | null
  const [error, setError] = useState(null)

  useEffect(() => {
    apiGet('/ingredients')
      .then((rows) => setIngredients([...rows].sort((a, b) => a.name.localeCompare(b.name))))
      .catch((e) => setError(e.message))
  }, [])

  useEffect(() => {
    sessionStorage.setItem(STORE, JSON.stringify({ source, found, lines, servings }))
  }, [source, found, lines, servings])

  async function extract(e) {
    e.preventDefault()
    setBusy('extract')
    setError(null)
    setCheck(null)
    try {
      const out = await apiSend('POST', '/import/extract', { source })
      const { lines: got, ...rest } = out
      setFound(rest)
      // `auto` = the grams the conversion gave for the matched ingredient; `grams` = typed.
      setLines(
        got.map((l) => ({ ...l, auto: l.grams, grams: '', ignored: l.status === 'ignored' })),
      )
      setServings(String(out.servings))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }

  const update = (i, patch) => {
    // Functional: an alias save can finish after another edit, so never use a stale `lines`.
    setLines((prev) => prev.map((l, n) => (n === i ? { ...l, ...patch } : l)))
    setCheck(null)
  }

  // Every match choice is remembered for the phrase (decision 0016).
  async function remember(i, ingredientId) {
    const line = lines[i]
    try {
      await apiSend('POST', '/import/alias', { phrase: line.name, ingredient_id: ingredientId })
    } catch (err) {
      setError(err.message)
      return
    }
    const ing = ingredients.find((x) => x.id === ingredientId)
    update(i, {
      ingredient_id: ingredientId,
      ingredient_name: ing?.name ?? null,
      status: ingredientId === null ? 'ignored' : 'matched',
      ignored: ingredientId === null,
      // A different ingredient means a different density or piece weight: recomputed on Check.
      auto: ingredientId === line.ingredient_id ? line.auto : null,
    })
  }

  async function runCheck() {
    setBusy('check')
    setError(null)
    try {
      setCheck(
        await apiSend('POST', '/import/check', {
          servings: Number(servings),
          lines: lines.map((l) => ({
            name: l.name,
            ingredient_id: l.ignored ? null : l.ingredient_id,
            quantity: l.quantity,
            unit: l.unit,
            grams: l.grams === '' ? null : Number(l.grams),
            ignored: l.ignored,
          })),
        }),
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }

  function reset() {
    setSource('')
    setFound(null)
    setLines([])
    setCheck(null)
    setError(null)
  }

  const open = lines.filter((l) => !l.ignored && (l.status === 'confirm' || !l.ingredient_id))
  const s = check?.per_serving

  return (
    <>
      <form className="form" onSubmit={extract}>
        <div>
          <Back />
          <h1>Paste a recipe</h1>
        </div>
        <label>
          Blog or YouTube link, or the recipe text
          <textarea
            rows={4}
            value={source}
            onChange={(e) => setSource(e.target.value)}
            placeholder="https://… or paste an Instagram caption"
            required
          />
        </label>
        <p className="muted small">Instagram links can't be read: paste the caption text.</p>
        <div className="actions">
          <button className="button primary" disabled={busy !== null}>
            {busy === 'extract' ? 'Reading…' : 'Read the recipe'}
          </button>
          {found && (
            <button type="button" className="button" onClick={reset}>
              Clear
            </button>
          )}
        </div>
        {error && <p className="error pre small">{error}</p>}
      </form>

      {found && (
        <section className="card" style={{ marginTop: 20 }}>
          <h1>{found.title}</h1>
          <p className="muted small">
            From {found.source === 'text' ? 'pasted text' : found.source}. Grams are raw or dry,
            for the whole recipe.
          </p>
          {found.warnings.map((w) => (
            <p key={w} className="warning small">
              {w}
            </p>
          ))}
          {found.match_error && (
            <p className="warning small">Matching didn't run: {found.match_error}</p>
          )}

          <ul className="list" style={{ marginTop: 12 }}>
            {lines.map((l, i) => (
              <li key={i} className={`row imp-line imp-${l.ignored ? 'ignored' : l.status}`}>
                <div className="row-head">
                  <strong className="small">{l.text}</strong>
                  <span className="badge">{STATUS_TEXT[l.ignored ? 'ignored' : l.status]}</span>
                </div>
                {!l.ignored && (
                  <div className="imp-controls">
                    <select
                      value={l.ingredient_id ?? ''}
                      onChange={(e) => remember(i, e.target.value ? Number(e.target.value) : null)}
                    >
                      <option value="">Choose a food</option>
                      {ingredients.map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.name}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      inputMode="decimal"
                      min="0"
                      step="any"
                      aria-label="grams"
                      placeholder={l.auto != null ? `${l.auto} g` : 'grams'}
                      value={l.grams}
                      onChange={(e) => update(i, { grams: e.target.value })}
                    />
                  </div>
                )}
                <div className="actions small" style={{ marginTop: 6 }}>
                  {!l.ignored && l.status === 'confirm' && (
                    <button
                      type="button"
                      className="button"
                      onClick={() => remember(i, l.ingredient_id)}
                    >
                      Yes, {l.ingredient_name}
                    </button>
                  )}
                  {!l.ignored && !l.ingredient_id && (
                    <Link className="button" to="/ingredients/new">
                      Add this food
                    </Link>
                  )}
                  {!l.ignored && l.status !== 'matched' && (
                    <button type="button" className="button" onClick={() => remember(i, null)}>
                      Ignore
                    </button>
                  )}
                  {l.ignored && (
                    <button
                      type="button"
                      className="button"
                      onClick={() =>
                        update(i, { ignored: false, status: 'unknown', ingredient_id: null })
                      }
                    >
                      Use it
                    </button>
                  )}
                </div>
                {l.warnings.length > 0 && !l.ignored && (
                  <p className="muted small" style={{ margin: '4px 0 0' }}>
                    {l.warnings.join('; ')}
                  </p>
                )}
              </li>
            ))}
          </ul>

          <div className="form">
            <label>
              Servings
              {found.servings_note && <span className="muted small"> ({found.servings_note})</span>}
              <input
                type="number"
                inputMode="numeric"
                min="1"
                max="50"
                value={servings}
                onChange={(e) => {
                  setServings(e.target.value)
                  setCheck(null)
                }}
              />
            </label>
            {open.length > 0 && (
              <p className="muted small">
                {open.length === 1 ? '1 line still needs' : `${open.length} lines still need`} a choice.
                Until then, the check leaves {open.length === 1 ? 'it' : 'them'} out.
              </p>
            )}
            <div className="actions">
              <button
                type="button"
                className="button primary"
                disabled={busy !== null || !(Number(servings) >= 1)}
                onClick={runCheck}
              >
                {busy === 'check' ? 'Checking…' : 'Does it fit my day?'}
              </button>
            </div>
          </div>
        </section>
      )}

      {check && (
        <section className={`card ${check.fit.fits ? 'verdict-base' : 'verdict-reject'}`}>
          <h1>
            {check.fit.fits ? 'Fits my day' : "Doesn't fit my day"}
            {check.missing.length > 0 && ' (incomplete)'}
          </h1>
          <p className="muted small">One serving of {servings}:</p>
          <div className="metrics">
            <span>
              <b>{s.kcal}</b> kcal
            </span>
            <span>
              <b>{s.protein_g} g</b> protein
            </span>
            <span>
              <b>{s.carbs_g} g</b> carbs
            </span>
            <span>
              <b>{s.fat_g} g</b> fat
            </span>
            <span>
              <b>₹{s.cost_inr}</b>
            </span>
          </div>
          {check.missing.length > 0 && (
            <div className="warning small" style={{ marginTop: 8 }}>
              Left out of the totals:
              <ul>
                {check.missing.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </div>
          )}

          {check.fit.fits ? (
            <p className="small" style={{ marginTop: 12 }}>
              Leaves {check.fit.rest_kcal} kcal and {check.fit.rest_protein_g} g protein for the
              other meals (one whey scoop already counted).
            </p>
          ) : (
            <ul className="small">
              {check.fit.problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          )}

          {check.tweak && (
            <>
              <p style={{ marginTop: 12 }}>
                <strong>
                  {check.tweak.feasible
                    ? 'To fit my day, per serving:'
                    : "Can't fit my day by changing amounts ±50%. Closest:"}
                </strong>
              </p>
              <ul className="small">
                {check.tweak.changes.map((c) => (
                  <li key={c.id}>
                    {c.name}: {c.to_g} g instead of {c.from_g} g
                  </li>
                ))}
              </ul>
              <div className="metrics">
                <span>
                  <b>{check.tweak.result.totals.kcal}</b> kcal
                </span>
                <span>
                  <b>{check.tweak.result.totals.protein_g} g</b> protein
                </span>
                <span>
                  <b>₹{check.tweak.result.totals.cost_inr}</b>
                </span>
              </div>
              {check.tweak.result.unmet.length > 0 && (
                <ul className="small">
                  {check.tweak.result.unmet.map((u) => (
                    <li key={u.limit}>{u.message}</li>
                  ))}
                </ul>
              )}
            </>
          )}

          <p className="muted small" style={{ marginTop: 12 }}>
            Grams used (whole recipe):{' '}
            {check.lines
              .filter((l) => l.grams != null)
              .map((l) => `${l.name} ${l.grams} g`)
              .join(', ')}
          </p>
          {check.lines.some((l) => l.warnings.length > 0) && (
            <p className="muted small">{check.lines.flatMap((l) => l.warnings).join('; ')}</p>
          )}
        </section>
      )}
    </>
  )
}
