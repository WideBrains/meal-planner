// The week in numbers (decisions 0018, 0023): missed limits first, then one meal type at a time:
// averages, most-used foods and where the protein came from. Money shows only in a missed budget. Every number comes from
// the API; the optional summary is LLM text checked on the server to repeat only those numbers.
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { cap, longDay, short, today } from '../foods.js'
import { Bar, Choice, MEAL_COLOR, Segments, TopBar } from '../ui.jsx'

const WINDOWS = [
  [1, 'This week'],
  [4, 'Last 4 weeks'],
]

function MealNumbers({ m }) {
  if (m.meals === 0) return <p className="card">No {m.meal_type} planned in this time.</p>
  const topMeals = Math.max(...m.most_used.map((u) => u.meals))
  const topShare = Math.max(...m.protein_sources.map((s) => s.share_pct))
  return (
    <>
      <div className="stats">
        <div style={{ background: MEAL_COLOR[m.meal_type] }}>
          <b>{Math.round(m.avg_protein_g)} g</b>protein on average
        </div>
        <div style={{ background: MEAL_COLOR[m.meal_type] }}>
          <b>{Math.round(m.avg_kcal)}</b>kcal on average
        </div>
      </div>

      <h2>Where the protein comes from</h2>
      <div className="group bars">
        {m.protein_sources.map((s) => (
          <Bar key={s.name} name={cap(short(s.name))} share={s.share_pct / topShare}>
            {s.share_pct}%
          </Bar>
        ))}
      </div>

      <h2>Most used foods</h2>
      <div className="group bars">
        {m.most_used.map((u) => (
          <Bar key={u.name} name={short(u.name)} share={u.meals / topMeals}>
            {u.meals}×, {u.amount}
          </Bar>
        ))}
      </div>
    </>
  )
}

function missText(x) {
  const fmt = (v) =>
    x.limit.includes('budget') ? `₹${v}` : x.limit.includes('kcal') ? `${v} kcal` : `${v} g`
  const over = x.limit.includes('cap') || x.limit.includes('budget')
  return `${fmt(x.gap)} ${over ? 'over' : 'under'} the ${x.limit}: ${fmt(x.value)}, limit ${fmt(x.bound)}`
}

export default function Insights() {
  const [params] = useSearchParams()
  const [start, setStart] = useState(params.get('week') || today())
  const [weeks, setWeeks] = useState(1)
  const [mealType, setMealType] = useState('breakfast')
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [summary, setSummary] = useState(null) // { summary, error }
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let current = true // a slow reply for another week must not replace this one
    setError(null)
    setData(null)
    setSummary(null)
    apiGet(`/insights?start=${start}&weeks=${weeks}`)
      .then((d) => current && setData(d))
      .catch((e) => current && setError(e.message))
    return () => {
      current = false
    }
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

  const shown = data?.meal_types.find((m) => m.meal_type === mealType)
  return (
    <section>
      <TopBar />
      <h1 className="page-title" style={{ marginBottom: 16 }}>
        Week in numbers
      </h1>
      <Segments label="Time" options={WINDOWS} value={weeks} onChange={setWeeks} />
      <input
        style={{ marginTop: 10 }}
        type="date"
        aria-label="Any day of the week to show"
        value={start}
        onChange={(e) => e.target.value && setStart(e.target.value)}
      />
      {error && <p className="error pre">{error}</p>}
      {!error && !data && <p>Loading…</p>}
      {data && (
        <>
          <h2>Limits</h2>
          {data.missed_days.length === 0 ? (
            <p className="card">
              {data.planned_meals
                ? `All ${data.complete_days} full days are within your limits.`
                : 'Nothing is planned in this time.'}
            </p>
          ) : (
            data.missed_days.map((d) => (
              <div key={d.date} className="warning">
                <strong>{longDay(d.date)}</strong>
                {d.misses.map((x) => (
                  <p key={`${x.meal_type}-${x.limit}`} style={{ margin: '6px 0 0', color: 'var(--ink)' }}>
                    {x.meal_type && `${cap(x.meal_type)}: `}
                    {missText(x)}
                    {x.note && <span className="muted small"> {x.note}</span>}
                  </p>
                ))}
              </div>
            ))
          )}
          {data.planned_meals > 0 && (
            <>
              <button type="button" className="button wide" disabled={busy} onClick={writeSummary}>
                {busy ? 'Writing…' : summary ? 'Write it again' : 'Sum it up in words'}
              </button>
              {summary?.summary && <p>{summary.summary}</p>}
              {summary?.error && <p className="error pre">No summary: {summary.error}</p>}
            </>
          )}
          <h2>By meal</h2>
          <Choice
            label="Meal"
            options={data.meal_types.map((m) => [m.meal_type, cap(m.meal_type)])}
            value={mealType}
            onChange={setMealType}
          />
          {shown && <MealNumbers m={shown} />}
          <p className="muted small">
            This is what was planned, at today's limits, so it can differ from Plan.
          </p>
        </>
      )}
    </section>
  )
}
