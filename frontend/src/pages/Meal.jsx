// One planned meal, and everything it touches (decision 0023): its foods, the other days with the
// same main food, how much of it I'm buying, and what I can do about it.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { cap, foodStyle, grams, longDay, markColor, monday, rupees, short, today, usesOf } from '../foods.js'
import { Back, Bar, RatingButtons } from '../ui.jsx'

export default function Meal() {
  const { date, meal: mealType } = useParams()
  const start = monday(date)
  const [menu, setMenu] = useState(null)
  const [recipe, setRecipe] = useState(null) // steps and prep time; the menu has the rest
  const [buying, setBuying] = useState([])
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null) // 'swap' | 'keep' | 'rate' | null

  useEffect(() => {
    apiGet(`/menu?start=${start}`)
      .then(setMenu)
      .catch((e) => setError(e.message))
  }, [start])

  const meal = menu?.days.find((d) => d.date === date)?.meals.find((m) => m.meal_type === mealType)
  const recipeId = meal?.recipe_id

  useEffect(() => {
    if (!recipeId) return
    let current = true // a swap can change the recipe before the first one has loaded
    setRecipe(null)
    Promise.all([apiGet(`/recipes/${recipeId}`), apiGet(`/menu/shopping?start=${start}`)])
      .then(([r, shop]) => {
        if (!current) return
        setRecipe(r)
        setBuying(shop.items)
      })
      .catch((e) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [recipeId, start])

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
  const swap = () => apiSend('POST', '/menu/swap', slot)
  const rate = (rating) =>
    run('rate', async () => {
      await apiSend('PUT', `/dishes/${meal.dish_id}/rating`, { rating })
      // "Never" also takes it off this week, unless it's kept or already eaten.
      if (rating === 'never' && !meal.locked && date >= today()) return swap()
      return apiGet(`/menu?start=${start}`)
    })

  if (!meal) {
    return (
      <section>
        <Back>Plan</Back>
        {error ? <p className="error pre">{error}</p> : <p>{menu ? 'This meal is not planned.' : 'Loading…'}</p>}
      </section>
    )
  }

  const items = [...meal.items].sort((a, b) => b.grams - a.grams)
  const main = meal.items.find((i) => i.name === meal.main_protein)
  const others = main
    ? usesOf(menu, main.id).filter((u) => !(u.date === date && u.meal?.meal_type === mealType))
    : []
  const buy = main && buying.find((i) => i.id === main.id)

  return (
    <section>
      <Back>Plan</Back>
      <div className="hero" style={foodStyle(meal.main_protein)}>
        <h1>{meal.name}</h1>
        <p>
          {cap(mealType)}, {longDay(date).toLowerCase() === 'today' ? 'today' : longDay(date)}
          {recipe?.prep_minutes > 0 && `, ${recipe.prep_minutes} min`}
        </p>
      </div>
      <div className="stats">
        <div>
          <b>{Math.round(meal.protein_g)} g</b>protein
        </div>
        <div>
          <b>{Math.round(meal.kcal)}</b>kcal
        </div>
        <div>
          <b>{rupees(meal.cost_inr)}</b>cost
        </div>
      </div>
      {error && <p className="error pre">{error}</p>}

      <h2>What goes in</h2>
      {items.map((i) => (
        <Link key={i.id} to={`/kitchen/${i.id}?week=${start}`} style={{ textDecoration: 'none' }}>
          <Bar
            name={short(i.name)}
            share={i.grams / items[0].grams}
            color={i.category === 'protein' ? markColor(i) : undefined}
          >
            {grams(i.grams)}
          </Bar>
        </Link>
      ))}
      <p className="muted small">Raw or dry weight, one serving.</p>

      <h2>Change it</h2>
      <div className="actions2">
        <button
          type="button"
          className="button"
          disabled={busy !== null || meal.locked}
          onClick={() => run('swap', swap)}
        >
          {busy === 'swap' ? 'Swapping…' : 'Swap'}
        </button>
        <button
          type="button"
          className="button"
          disabled={busy !== null}
          aria-pressed={meal.locked}
          onClick={() =>
            run('keep', () => apiSend('POST', '/menu/lock', { ...slot, locked: !meal.locked }))
          }
        >
          {meal.locked ? 'Kept' : 'Keep'}
        </button>
      </div>
      {meal.dish_id !== null && (
        <>
          <p className="muted small">How often should this dish come up?</p>
          <RatingButtons rating={meal.rating} disabled={busy !== null} onRate={rate} />
        </>
      )}

      {recipe?.steps.length > 0 && (
        <>
          <h2>How to make it</h2>
          <ol className="steps">
            {recipe.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </>
      )}

      {main && (
        <>
          <h2>Other days with {short(main.name).toLowerCase()}</h2>
          {others.map((u) => (
            <Link
              key={`${u.date}-${u.meal?.meal_type}`}
              className="line"
              to={u.meal ? `/plan/${u.date}/${u.meal.meal_type}` : `/?day=${u.date}`}
            >
              <i className="mark" style={foodStyle(main.name)} />
              <span>
                {u.meal ? u.meal.name : 'Top up'}
                <small>{longDay(u.date)}</small>
              </span>
              <span>{grams(u.grams)}</span>
            </Link>
          ))}
          {others.length === 0 && <p className="muted">None this week.</p>}
          {buy && (
            <Link className="line" to={`/shop?week=${start}`}>
              <i className="mark" />
              <span>On the shopping list</span>
              <span>{grams(buy.grams_to_buy)}</span>
            </Link>
          )}
        </>
      )}
    </section>
  )
}
