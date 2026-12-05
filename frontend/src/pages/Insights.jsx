// Insights per meal type (decision 0018): averages, most-used ingredients, protein cost by
// source, cheapest protein sources and missed limits. Every number comes from the API; the
// optional summary is LLM text checked on the server to repeat only those numbers.
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { today } from './Menu.jsx'

function dayLabel(iso) {
  return new Date(`${iso}T00:00`).toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
}

function MealCard({ m }) {
  return (
    <div className="card day">
      <div className="row-head">
        <strong className="cap">{m.meal_type}</strong>
        <span className="muted small">{m.meals} planned</span>
      </div>
      {m.meals === 0 ? (
        <p className="muted small">Nothing planned in this window.</p>
      ) : (
        <>
          <div className="metrics">
            <span>
              avg <b>{m.avg_kcal}</b> kcal
            </span>
            <span>
              <b>{m.avg_protein_g}</b> g P
            </span>
            <span>
              <b>₹{m.avg_cost_inr}</b>
            </span>
          </div>
          <h2 className="ins-head">Most used</h2>
          <table className="portions small">
            <tbody>
              {m.most_used.map((u) => (
                <tr key={u.name}>
                  <td>{u.name}</td>
                  <td className="num muted">{u.meals}×</td>
                  <td className="num muted">{u.grams} g</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h2 className="ins-head">Protein by source</h2>
          <table className="portions small">
            <tbody>
              {m.protein_sources.map((s) => (
                <tr key={s.name}>
                  <td>{s.name}</td>
                  <td className="num muted">
                    {s.protein_g} g · {s.share_pct}%
                  </td>
                  <td className="num">
                    {s.inr_per_g_protein === null ? '' : `₹${s.inr_per_g_protein}/g`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {m.cheapest.length > 0 && (
        <>
          <h2 className="ins-head">Cheapest protein for {m.meal_type}</h2>
          <table className="portions small">
            <tbody>
              {m.cheapest.map((c) => (
                <tr key={c.name}>
                  <td>
                    {c.name}
                    {!c.used && <span className="badge">not used</span>}
                  </td>
                  <td className="num muted">{c.protein_per_100g} g/100 g</td>
                  <td className="num">₹{c.inr_per_g_protein}/g</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

function missText(x) {
  const unit = x.limit.includes('budget') ? '₹' : x.limit.includes('kcal') ? ' kcal' : ' g'
  const fmt = (v) => (unit === '₹' ? `₹${v}` : `${v}${unit}`)
  const over = x.limit.includes('cap') || x.limit.includes('budget')
  return `${x.meal_type ?? 'Day'}: ${fmt(x.value)} vs ${x.limit} ${fmt(x.bound)} (${over ? 'over' : 'short'} by ${fmt(x.gap)})`
}

export default function Insights() {
  const [params] = useSearchParams()
  const [start, setStart] = useState(params.get('start') || today())
  const [weeks, setWeeks] = useState(1)
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [summary, setSummary] = useState(null) // { summary, error }
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setError(null)
    setData(null)
    setSummary(null)
    apiGet(`/insights?start=${start}&weeks=${weeks}`)
      .then(setData)
      .catch((e) => setError(e.message))
  }, [start, weeks])

  async function writeSummary() {
    setBusy(true)
    try {
      setSummary(await apiSend('POST', '/insights/summary', { start, weeks }))
    } catch (e) {
      setSummary({ summary: null, error: e.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section>
      <div className="toolbar">
        <h1 className="page-title">Insights</h1>
        <Link className="button" to="/menu">
          Menu
        </Link>
      </div>
      <div className="menu-controls">
        <label className="small muted">
          Week from{' '}
          <input type="date" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} />
        </label>
      </div>
      <div className="chips">
        {[1, 4].map((w) => (
          <button
            key={w}
            type="button"
            className={weeks === w ? 'chip active' : 'chip'}
            onClick={() => setWeeks(w)}
          >
            {w === 1 ? 'This week' : '4 weeks to it'}
          </button>
        ))}
      </div>
      {error && <p className="error pre">{error}</p>}
      {!error && !data && <p>Loading…</p>}
      {data && (
        <>
          <p className="muted small">
            {dayLabel(data.first)} – {dayLabel(data.last)} · {data.planned_meals} planned meals ·{' '}
            {data.complete_days} complete days. Planned, not eaten; recomputed at today's prices
            and limits, so it can differ from the Menu page.
          </p>
          {data.planned_meals > 0 && (
            <div className="card day">
              <button type="button" className="button" disabled={busy} onClick={writeSummary}>
                {busy ? 'Writing…' : summary ? 'Rewrite summary' : 'Write summary'}
              </button>
              {summary?.summary && <p className="ins-summary">{summary.summary}</p>}
              {summary?.error && <p className="error small pre">No summary: {summary.error}</p>}
            </div>
          )}
          {data.meal_types.map((m) => (
            <MealCard key={m.meal_type} m={m} />
          ))}
          <h2 className="page-title ins-section">Missed limits</h2>
          {data.missed_days.length === 0 ? (
            <p className="card small">
              {data.planned_meals ? 'No limits missed.' : 'Nothing planned in this window.'}
            </p>
          ) : (
            data.missed_days.map((d) => (
              <div key={d.date} className="card day">
                <strong>{dayLabel(d.date)}</strong>
                <ul className="ins-misses small">
                  {d.misses.map((x) => (
                    <li key={`${x.meal_type}-${x.limit}`}>
                      {missText(x)}
                      {x.note && <div className="muted">{x.note}</div>}
                    </li>
                  ))}
                </ul>
              </div>
            ))
          )}
        </>
      )}
    </section>
  )
}
