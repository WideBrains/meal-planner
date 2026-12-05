// App shell: header, routed page area, and bottom nav (thumb-reachable on a phone).
// Later phases add routes here; no state library, pages fetch what they need.
// When the API answers 401, the token form replaces the page (decision 0020).
import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { TOKEN_NEEDED_EVENT, setToken } from './api.js'
import Home from './pages/Home.jsx'
import Import from './pages/Import.jsx'
import IngredientForm from './pages/IngredientForm.jsx'
import Ingredients from './pages/Ingredients.jsx'
import Insights from './pages/Insights.jsx'
import Judge from './pages/Judge.jsx'
import Menu from './pages/Menu.jsx'
import RecipeDetail from './pages/RecipeDetail.jsx'
import Recipes from './pages/Recipes.jsx'
import Shopping from './pages/Shopping.jsx'
import Solver from './pages/Solver.jsx'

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
  useEffect(() => {
    const show = () => setNeedToken(true)
    window.addEventListener(TOKEN_NEEDED_EVENT, show)
    return () => window.removeEventListener(TOKEN_NEEDED_EVENT, show)
  }, [])

  return (
    <div className="shell">
      <header className="topbar">Meal Planner</header>
      <main className="content">
        {needToken ? (
          <TokenForm />
        ) : (
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/ingredients" element={<Ingredients />} />
            <Route path="/ingredients/new" element={<IngredientForm />} />
            <Route path="/ingredients/:id" element={<IngredientForm />} />
            <Route path="/solver" element={<Solver />} />
            <Route path="/recipes" element={<Recipes />} />
            <Route path="/recipes/:id" element={<RecipeDetail />} />
            <Route path="/menu" element={<Menu />} />
            <Route path="/shopping" element={<Shopping />} />
            <Route path="/judge" element={<Judge />} />
            <Route path="/import" element={<Import />} />
            <Route path="/insights" element={<Insights />} />
          </Routes>
        )}
      </main>
      <nav className="bottomnav">
        <NavLink to="/" end>
          Home
        </NavLink>
        <NavLink to="/ingredients">Ingredients</NavLink>
        <NavLink to="/solver">Solver</NavLink>
        <NavLink to="/recipes">Recipes</NavLink>
        <NavLink to="/menu">Menu</NavLink>
        <NavLink to="/judge">Judge</NavLink>
      </nav>
    </div>
  )
}
