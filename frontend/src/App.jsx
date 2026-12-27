// App shell: the routed page and the floating nav (thumb-reachable on a phone): a pill of three
// places and a separate round + button (decisions 0023, 0028). No state library: pages read the
// phone's copies, which are brought up to date here (0033).
// When the API answers 401, the token form replaces the page (decision 0020).
import { useEffect, useState } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router-dom'
import { TOKEN_NEEDED_EVENT, setToken } from './api.js'
import { refresh, usePending } from './saved.js'
import Add from './pages/Add.jsx'
import Dish from './pages/Dish.jsx'
import Fit from './pages/Fit.jsx'
import Food from './pages/Food.jsx'
import Import from './pages/Import.jsx'
import IngredientForm from './pages/IngredientForm.jsx'
import Insights from './pages/Insights.jsx'
import Judge from './pages/Judge.jsx'
import Kitchen from './pages/Kitchen.jsx'
import Meal from './pages/Meal.jsx'
import Plan from './pages/Plan.jsx'
import RecipeDetail from './pages/RecipeDetail.jsx'
import Settings from './pages/Settings.jsx'
import Shop from './pages/Shop.jsx'
import Solver from './pages/Solver.jsx'
import { Icon, useSlow } from './ui.jsx'

// Which place each path belongs to, so the nav shows where I am on inner pages too.
const PLACES = [
  ['/', 'Plan', ['/plan', '/insights', '/settings']],
  ['/shop', 'Shop', ['/shop']],
  ['/kitchen', 'Kitchen', ['/kitchen', '/dishes', '/recipes', '/products']],
]
const ADD_PATHS = ['/add', '/judge', '/import', '/solver', '/ingredients']

// One field. After saving, reload so every page refetches with the token instead of each
// page needing a retry path.
function TokenForm() {
  const [value, setValue] = useState('')
  function save(e) {
    e.preventDefault()
    setToken(value.trim())
    window.location.reload()
  }
  return (
    <form className="card form" onSubmit={save}>
      <h1>App token</h1>
      <p className="muted">
        Enter the APP_TOKEN set on the backend. It is stored on this device only (once in the browser, once in
        the home-screen app).
      </p>
      <label>
        Token
        <input
          type="password"
          autoComplete="current-password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          required
        />
      </label>
      <button className="button primary" type="submit">
        Save
      </button>
    </form>
  )
}

// A change made while the server sleeps is lost if I close the app before it is sent, so say so.
function Waiting() {
  const slow = useSlow(usePending() > 0)
  return (
    <div className="toast-space" role="status">
      {slow && (
        <div className="toast">
          <span>Saving. Keep the app open…</span>
        </div>
      )}
    </div>
  )
}

const REFRESH_MS = 5 * 60_000 // coming back sooner than this, nothing will have changed

export default function App() {
  const [needToken, setNeedToken] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => {
    const show = () => setNeedToken(true)
    window.addEventListener(TOKEN_NEEDED_EVENT, show)
    return () => window.removeEventListener(TOKEN_NEEDED_EVENT, show)
  }, [])
  // The home-screen app stays open for days, so opening it again counts as a start too.
  useEffect(() => {
    let last = Date.now()
    refresh()
    const again = () => {
      if (document.visibilityState !== 'visible' || Date.now() - last < REFRESH_MS) return
      last = Date.now()
      refresh()
    }
    document.addEventListener('visibilitychange', again)
    window.addEventListener('online', refresh)
    return () => {
      document.removeEventListener('visibilitychange', again)
      window.removeEventListener('online', refresh)
    }
  }, [])
  // A new page starts at the top; HashRouter keeps the old scroll position otherwise.
  // Braces matter: newer browsers return a promise here, which React would take for a clean-up.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  const at = (paths) => paths.some((p) => pathname.startsWith(p))
  return (
    <div className="shell">
      <main className="content">
        {needToken ? (
          <TokenForm />
        ) : (
          <Routes>
            <Route path="/" element={<Plan />} />
            <Route path="/plan/:date/:meal" element={<Meal />} />
            <Route path="/insights" element={<Insights />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/shop" element={<Shop />} />
            <Route path="/kitchen" element={<Kitchen />} />
            <Route path="/kitchen/:id" element={<Food />} />
            <Route path="/dishes/:id" element={<Dish />} />
            <Route path="/recipes/:id" element={<RecipeDetail />} />
            <Route path="/products/:id" element={<Fit />} />
            <Route path="/add" element={<Add />} />
            <Route path="/judge" element={<Judge />} />
            <Route path="/import" element={<Import />} />
            <Route path="/solver" element={<Solver />} />
            <Route path="/ingredients/new" element={<IngredientForm key="new" />} />
            <Route path="/kitchen/:id/edit" element={<IngredientForm />} />
          </Routes>
        )}
      </main>
      <Waiting />
      <div className="dock">
        <nav className="nav" aria-label="Main">
          {PLACES.map(([to, label, paths]) => (
            <Link key={to} to={to} aria-current={pathname === to || at(paths) ? 'page' : undefined}>
              {label}
            </Link>
          ))}
        </nav>
        <Link to="/add" className="add" aria-label="Add" aria-current={at(ADD_PATHS) ? 'page' : undefined}>
          <Icon name="plus" size={22} width={2.5} />
        </Link>
      </div>
    </div>
  )
}
