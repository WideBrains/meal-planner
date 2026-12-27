// One planned meal (decisions 0023, 0025, 0028): a card in the meal's colour, how to make it,
// what goes in, then how often the dish should come up.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { cap, longDay, monday, slotOf, today } from '../foods.js'
import { savedMenu, saveMenu } from '../saved.js'
import { GoesIn, Heart, MEAL_COLOR, Macros, Method, NeverButton, RatingButtons, TopBar } from '../ui.jsx'

export default function Meal() {
  const { date, meal: mealType } = useParams()
  const start = monday(date)
  const [menu, setMenu] = useState(() => savedMenu(start))
  const [fresh, setFresh] = useState(false) // false while the menu is the phone's saved copy
  const [recipe, setRecipe] = useState(null) // steps and prep time; the menu has the rest
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null) // 'swap' | 'keep' | 'rate' | null

  useEffect(() => {
    apiGet(`/menu?start=${start}`)
      .then((m) => {
        setMenu(m)
        setFresh(true)
      })
      .catch((e) => setError(e.message))
  }, [start])

  useEffect(() => {
    if (fresh && menu) saveMenu(menu)
  }, [fresh, menu])

  const meal = menu?.days.find((d) => d.date === date)?.meals.find((m) => m.meal_type === mealType)
  const recipeId = meal?.recipe_id

  useEffect(() => {
    if (!recipeId) return
    let current = true // a swap can change the recipe before the first one has loaded
    setRecipe(null)
    apiGet(`/recipes/${recipeId}`)
      .then((r) => current && setRecipe(r))
      .catch((e) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [recipeId])

  async function run(key, request) {
    setBusy(key)
    setError(null)
    try {
      setMenu(await request())
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(null)
    }
  }

  const slot = { start, date, meal_type: mealType }
  const swap = () => apiSend('POST', '/menu/swap', slotOf(date, meal))
  const rate = (rating) =>
    run('rate', async () => {
      await apiSend('PUT', `/dishes/${meal.dish_id}/rating`, { rating })
      // "Remove" also takes it off this week, unless it's kept or already eaten.
      if (rating === 'never' && !meal.locked && date >= today()) return swap()
      return apiGet(`/menu?start=${start}`)
    })

  if (!meal) {
    return (
      <section>
        <TopBar back="Back to Plan" />
        {error ? (
          <p className="error pre">{error}</p>
        ) : (
          <p>{fresh ? 'This meal is not planned.' : 'Loading…'}</p>
        )}
      </section>
    )
  }

  const wait = busy !== null || !fresh
  const fixed = meal.locked || date < today()
  const like = (favourite) =>
    run('like', async () => {
      await apiSend('PUT', `/dishes/${meal.dish_id}/favourite`, { favourite })
      return apiGet(`/menu?start=${start}`)
    })
  return (
    <section>
      <TopBar back="Back to Plan">
        <button
          type="button"
          className="pill quiet"
          disabled={wait}
          aria-pressed={meal.locked}
          onClick={() => run('keep', () => apiSend('POST', '/menu/lock', { ...slot, locked: !meal.locked }))}
        >
          {meal.locked ? 'Kept' : 'Keep'}
        </button>
        <button type="button" className="pill" disabled={wait || fixed} onClick={() => run('swap', swap)}>
          Change it
        </button>
      </TopBar>
      <div className="card tone hero" style={{ '--c': MEAL_COLOR[mealType] }}>
        <div className="hero-head">
          <p className="label">
            {cap(mealType)}, {longDay(date).toLowerCase() === 'today' ? 'today' : longDay(date)}
            {recipe?.prep_minutes > 0 && `, ${recipe.prep_minutes} min`}
          </p>
          {meal.dish_id !== null && (
            <Heart on={meal.favourite} disabled={wait} label={`Like ${meal.name}`} onToggle={like} />
          )}
        </div>
        <h1>{meal.name}</h1>
        <Macros of={meal} />
      </div>
      {meal.note && <p className="card">{meal.note}</p>}
      {error && <p className="error pre">{error}</p>}

      <h2>How to make it</h2>
      {recipe ? <Method steps={recipe.steps} /> : !error && <p className="muted">Loading…</p>}

      <h2>
        What goes in<small>Raw or dry weight, one serving</small>
      </h2>
      <GoesIn items={meal.items} to={(i) => `/kitchen/${i.id}?week=${start}`} />

      {meal.dish_id !== null && (
        <>
          <h2>How often should it come up</h2>
          <RatingButtons rating={meal.rating} disabled={wait} onRate={rate} />
          <NeverButton rating={meal.rating} disabled={wait} onRate={rate} />
        </>
      )}
    </section>
  )
}
