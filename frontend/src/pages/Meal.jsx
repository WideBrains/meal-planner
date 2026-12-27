// One planned meal (decisions 0023, 0025, 0028): a card in the meal's colour, how to make it,
// what goes in, then how often the dish should come up.
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { cap, longDay, monday, slotOf, today } from '../foods.js'
import { changeMenu, menuPath, setDish, useSaved } from '../saved.js'
import {
  GoesIn,
  Heart,
  Loading,
  MEAL_COLOR,
  Macros,
  Method,
  NeverButton,
  RatingButtons,
  TopBar,
} from '../ui.jsx'

export default function Meal() {
  const { date, meal: mealType } = useParams()
  const start = monday(date)
  const { data: menu, error: menuError, loaded } = useSaved(menuPath(start))
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const meal = menu?.days.find((d) => d.date === date)?.meals.find((m) => m.meal_type === mealType)
  // Steps and prep time; the menu has the rest.
  const { data: recipe, error: recipeError } = useSaved(meal ? `/recipes/${meal.recipe_id}` : null)

  async function run(request) {
    setBusy(true)
    setError(null)
    try {
      await request()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const slot = { start, date, meal_type: mealType }
  const swap = () => changeMenu('/menu/swap', slotOf(date, meal))
  const rate = (rating) =>
    run(async () => {
      await setDish(meal.dish_id, 'rating', rating, meal.rating)
      // "Remove" also takes it off this week, unless it's kept or already eaten.
      if (rating === 'never' && !meal.locked && date >= today()) await swap()
    })
  const like = (favourite) => run(() => setDish(meal.dish_id, 'favourite', favourite, meal.favourite))

  if (!meal) {
    return (
      <section>
        <TopBar back="Back to Plan" />
        {menuError ? (
          <p className="error pre">{menuError}</p>
        ) : (
          <p>{loaded ? 'This meal is not planned.' : <Loading />}</p>
        )}
      </section>
    )
  }

  const fixed = meal.locked || date < today()
  return (
    <section>
      <TopBar back="Back to Plan">
        <button
          type="button"
          className="pill quiet"
          disabled={busy}
          aria-pressed={meal.locked}
          onClick={() => run(() => changeMenu('/menu/lock', { ...slot, locked: !meal.locked }))}
        >
          {meal.locked ? 'Kept' : 'Keep'}
        </button>
        <button type="button" className="pill" disabled={busy || fixed} onClick={() => run(swap)}>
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
            <Heart on={meal.favourite} disabled={busy} label={`Like ${meal.name}`} onToggle={like} />
          )}
        </div>
        <h1>{meal.name}</h1>
        <Macros of={meal} />
      </div>
      {meal.note && <p className="card">{meal.note}</p>}
      {error && <p className="error pre">{error}</p>}

      <h2>How to make it</h2>
      {recipe ? <Method steps={recipe.steps} /> : <p className="muted">{recipeError ?? <Loading />}</p>}

      <h2>
        What goes in<small>Raw or dry weight, one serving</small>
      </h2>
      <GoesIn items={meal.items} to={(i) => `/kitchen/${i.id}?week=${start}`} />

      {meal.dish_id !== null && (
        <>
          <h2>How often should it come up</h2>
          <RatingButtons rating={meal.rating} disabled={busy} onRate={rate} />
          <NeverButton rating={meal.rating} disabled={busy} onRate={rate} />
        </>
      )}
    </section>
  )
}
