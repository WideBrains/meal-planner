// Settings: is everything working, how the plans are doing, and which version this phone has
// (decision 0026). Every number comes from GET /status; nothing here changes the plan.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet } from '../api.js'
import { monday, short, today } from '../foods.js'
import { Icon, TopBar } from '../ui.jsx'

const clock = (iso) =>
  new Date(iso).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })

// File names change with their content, so a different script in the page on the server means a
// newer version.
async function newerVersion() {
  const res = await fetch(`${import.meta.env.BASE_URL}index.html`, { cache: 'no-store' })
  if (!res.ok) throw new Error('not reachable')
  const page = new DOMParser().parseFromString(await res.text(), 'text/html')
  const scripts = (doc) =>
    [...doc.querySelectorAll('script[type=module][src]')].map((s) => s.getAttribute('src')).join()
  return scripts(page) !== scripts(document)
}

// One line under the title, not a panel: I rarely need it (0028).
function Updates() {
  const [state, setState] = useState(null) // 'checking' | 'latest' | 'ready' | 'failed'
  async function check() {
    setState('checking')
    try {
      setState((await newerVersion()) ? 'ready' : 'latest')
    } catch {
      setState('failed')
    }
  }
  return (
    <p className="version" role="status">
      {state === 'ready' ? (
        <>
          A newer version is ready.{' '}
          <button type="button" className="link-button" onClick={() => window.location.reload()}>
            Update now
          </button>
        </>
      ) : state === 'latest' ? (
        'You have the latest version.'
      ) : state === 'failed' ? (
        "Couldn't check. Are you online?"
      ) : (
        <>
          Version from {clock(__BUILT__)}.{' '}
          <button type="button" className="link-button" disabled={state === 'checking'} onClick={check}>
            {state === 'checking' ? 'Checking…' : 'Check for updates'}
          </button>
        </>
      )}
    </p>
  )
}

function Fact({ name, bad, children }) {
  return (
    <div className={bad ? 'bad' : undefined}>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  )
}

export default function Settings() {
  const [s, setStatus] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiGet(`/status?start=${monday(today())}`)
      .then(setStatus)
      .catch((e) => setError(e.message))
  }, [])

  return (
    <section>
      <TopBar />
      <h1 className="page-title">Settings</h1>
      <Updates />

      <h2>Health</h2>
      {!s && !error && <p className="muted">Checking…</p>}
      {error && (
        <dl className="facts">
          <Fact name="Backend" bad>
            Not working
          </Fact>
          <p className="error small pre">{error}</p>
        </dl>
      )}
      {s && (
        <>
          <dl className="facts">
            <Fact name="Backend">Working since {clock(s.started)}</Fact>
            <Fact name="Saved data">
              {s.database === 'sqlite' ? 'Working, kept on the Mac' : 'Working, kept online'}
            </Fact>
            <Fact name="Claude" bad={!s.claude_ready}>
              {s.claude_ready
                ? `Key set, ${s.claude_calls} of ${s.claude_calls_max} uses today`
                : 'No key, so no scanning or new dishes'}
            </Fact>
            <Fact name="This week">{s.this_week ? 'Planned' : 'Plans when you open it'}</Fact>
            <Fact name="Next week">{s.next_week ? 'Planned' : 'Plans on Friday, or when you open it'}</Fact>
            {s.foods_without_dishes.length > 0 && (
              <Fact name="Waiting for dishes">{s.foods_without_dishes.map(short).join(', ')}</Fact>
            )}
          </dl>
          {s.foods_to_check.length > 0 && (
            <details className="fold">
              <summary>
                Foods with values to check: {s.foods_to_check.length} of {s.foods}
              </summary>
              <div className="group">
                {s.foods_to_check.map((f) => (
                  <Link key={f.id} className="line" to={`/kitchen/${f.id}/edit`}>
                    <span>
                      {f.name}
                      <small>{f.why}</small>
                    </span>
                    <span className="chev">
                      <Icon name="chevron" size={16} />
                    </span>
                  </Link>
                ))}
              </div>
            </details>
          )}

          <h2>Last 4 weeks</h2>
          {s.days === 0 ? (
            <p className="card">Nothing planned yet.</p>
          ) : (
            <dl className="facts">
              <Fact name="Days within your limits" bad={s.days_on_target < s.days}>
                {s.days_on_target} of {s.days}
              </Fact>
              <Fact name="Protein a day">
                {s.avg_protein_g} g, at least {s.daily_protein_min}
              </Fact>
              <Fact name="Calories a day">
                {s.avg_kcal}, at most {s.daily_kcal_max}
              </Fact>
              <Fact name="Different dishes">{s.different_dishes}</Fact>
              {s.most_planned.map(([name, times]) => (
                <Fact key={name} name={name}>
                  {times} times
                </Fact>
              ))}
              <Fact name="Dishes in the mix">
                {s.dishes}
                {s.dishes_removed > 0 && `, ${s.dishes_removed} removed`}
              </Fact>
            </dl>
          )}
          <Link
            className="card tone meal"
            style={{ '--c': 'var(--breakfast)', marginTop: 12 }}
            to="/insights"
          >
            <div className="hero-head">
              <div>
                <p className="label">This week and the last 4</p>
                <h2>Week in numbers</h2>
              </div>
              <span className="heart" aria-hidden="true">
                <Icon name="chevron" />
              </span>
            </div>
          </Link>
        </>
      )}
    </section>
  )
}
