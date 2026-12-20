// App shell: the routed page and the bottom nav (thumb-reachable on a phone). Three places and a
// + button (decision 0023). No state library: pages fetch what they need.
// When the API answers 401, the token form replaces the page (decision 0020).
import { useEffect, useState } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router-dom'
import { TOKEN_NEEDED_EVENT, setToken } from './api.js'
import Add from './pages/Add.jsx'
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

// Which place each path belongs to, so the nav shows where I am on inner pages too.
const PLACES = [
  ['/', 'Plan', ['/plan', '/insights', '/settings']],
  ['/shop', 'Shop', ['/shop']],
  ['/kitchen', 'Kitchen', ['/kitchen', '/recipes', '/products']],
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
        Enter the APP_TOKEN set on the backend. It is stored on this device only (once in the
        browser, once in the home-screen app).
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

export default function App() {
  const [needToken, setNeedToken] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => {
    const show = () => setNeedToken(true)
    window.addEventListener(TOKEN_NEEDED_EVENT, show)
    return () => window.removeEventListener(TOKEN_NEEDED_EVENT, show)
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
      <nav className="nav">
        {PLACES.map(([to, label, paths]) => (
          <Link key={to} to={to} aria-current={pathname === to || at(paths) ? 'page' : undefined}>
            {label}
          </Link>
        ))}
        <Link
          to="/add"
          className="add"
          aria-label="Add"
          aria-current={at(ADD_PATHS) ? 'page' : undefined}
        >
          <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
            <path d="M10 3v14M3 10h14" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
          </svg>
        </Link>
      </nav>
    </div>
  )
}
