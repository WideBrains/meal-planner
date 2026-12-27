// "Does this product fit my day, and what does it replace?" (decision 0022). The API tries it on
// several random days; this page shows the verdict and one day before and after.
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { apiGet } from '../api.js'
import { today, usesOf } from '../foods.js'
import { changeMenu } from '../saved.js'
import { Back } from '../ui.jsx'

const VERDICT = {
  fits: ['base', 'Fits your day'],
  sometimes: ['bridge', 'Fits on some days'],
  no: ['reject', "Doesn't fit your day"],
}

const linesOf = (day) => [...day.meals, ...day.bridges.map((b) => `Top up: ${b}`)]

// Lines that aren't in the other day are the change, so they stand out.
function Day({ title, day, other }) {
  const same = new Set(linesOf(other))
  return (
    <>
      <h2>{title}</h2>
      <p className="muted small">
        {day.kcal} kcal, {day.protein_g} g protein
      </p>
      <ul className="day-lines">
        {linesOf(day).map((line) => (
          <li key={line} className={same.has(line) ? undefined : 'changed'}>
            {line}
          </li>
        ))}
      </ul>
    </>
  )
}

export default function Fit() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [fit, setFit] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let current = true
    setFit(null)
    setError(null)
    apiGet(`/products/${id}/fit`)
      .then((f) => current && setFit(f))
      .catch((e) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [id])

  async function use() {
    setBusy(true)
    setError(null)
    try {
      const menu = await changeMenu('/menu/use', {
        start: today(),
        today: today(),
        ingredient_id: Number(id),
      })
      const day = usesOf(menu, Number(id)).find((u) => u.date >= today())
      navigate(day ? `/?day=${day.date}` : '/') // land on the day it went into
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  // Already in the rotation: the day "without" it may contain it, so there's nothing to compare.
  const known = fit?.before && linesOf(fit.before).some((l) => l.includes(fit.name))
  const [style, title] = fit ? VERDICT[fit.verdict] : []
  return (
    <section>
      <Back />
      {error && <p className="error pre">{error}</p>}
      {!error && !fit && <p>Trying it on a few days…</p>}
      {fit && (
        <div className={`verdict-${style}`}>
          <p className="muted" style={{ margin: 0 }}>
            {fit.name}
          </p>
          <h1>{title}</h1>
          <div className="stats" style={{ marginTop: 16 }}>
            <div>
              <b>{fit.serving_protein_g} g</b>protein in {fit.serving_g} g
            </div>
            <div>
              <b>{fit.serving_kcal}</b>kcal
            </div>
            <div>
              <b>{fit.share_pct}%</b>of days tried
            </div>
          </div>
          <p>
            {fit.replaces
              ? `Have it instead of ${fit.replaces}.`
              : 'Have it as a snack. The rest of the day changes to make room.'}
          </p>
          {fit.verdict !== 'no' && (
            <button type="button" className="button primary" disabled={busy} onClick={use}>
              {busy ? 'Planning…' : 'Use it this week'}
            </button>
          )}
          {fit.before && fit.after && (
            <>
              {!known && <Day title="A day without it" day={fit.before} other={fit.after} />}
              <Day
                title={known ? 'A day with it' : 'The same day with it'}
                day={fit.after}
                other={fit.before}
              />
            </>
          )}
          <p className="muted small">
            If you do nothing, the planner brings it in by itself when it suits a day.
          </p>
        </div>
      )}
    </section>
  )
}
