// One food and everything it touches (decision 0023): what it gives, when I'm eating it in
// the week I came from (or this one), how much I'm buying, and the dishes that use it.
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { foodStyle, grams, longDay, markColor, monday, rupees, short, today, usesOf, weekText } from '../foods.js'
import { Back, DishCard, RatingButtons } from '../ui.jsx'

export default function Food() {
  const { id: idText } = useParams()
  const id = Number(idText)
  const [params] = useSearchParams()
  const start = monday(params.get('week') || today())
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    setData(null)
    setError(null)
    Promise.all([
      apiGet('/ingredients'), // no single-food endpoint; the list is small
      apiGet(`/ingredients/${id}/pref`),
      apiGet(`/menu?start=${start}`),
      apiGet(`/menu/shopping?start=${start}`),
      apiGet('/dishes'),
    ])
      .then(([foods, pref, menu, shop, dishes]) => {
        const food = foods.find((f) => f.id === id)
        if (!food) throw new Error('This food no longer exists.')
        setData({
          food,
          pref,
          uses: usesOf(menu, id),
          buy: shop.items.find((i) => i.id === id),
          dishes: dishes.filter((d) => d.ingredients.includes(food.name)),
        })
      })
      .catch((e) => setError(e.message))
  }, [id, start])

  async function rateFood(rating) {
    try {
      await apiSend('PUT', `/ingredients/${id}/pref`, { serving_g: data.pref.serving_g, rating })
      setData((d) => ({ ...d, pref: { ...d.pref, rating } }))
    } catch (e) {
      setError(e.message)
    }
  }

  async function rateDish(dish, rating) {
    try {
      await apiSend('PUT', `/dishes/${dish.id}/rating`, { rating })
      setData((d) => ({
        ...d,
        dishes: d.dishes.map((x) => (x.id === dish.id ? { ...x, rating } : x)),
      }))
    } catch (e) {
      setError(e.message)
    }
  }

  if (!data) {
    return (
      <section>
        <Back />
        {error ? <p className="error pre">{error}</p> : <p>Loading…</p>}
      </section>
    )
  }
  const { food, pref, uses, buy, dishes } = data
  const style =
    food.category === 'protein' ? foodStyle(food.name) : { background: 'var(--panel-2)' }

  return (
    <section>
      <Back />
      <div className="hero" style={style}>
        <h1>{short(food.name)}</h1>
        <p>
          {food.protein_g} g protein in {food.kcal} kcal, per 100 g
        </p>
      </div>
      <div className="stats">
        <div>
          <b>{rupees(food.price_inr_per_kg)}</b>per kg
        </div>
        <div>
          <b>{food.cost_per_10g_protein === null ? '–' : `₹${food.cost_per_10g_protein}`}</b>per 10 g
          protein
        </div>
        <div>
          <b>{food.protein_per_100kcal === null ? '–' : `${food.protein_per_100kcal} g`}</b>protein per
          100 kcal
        </div>
      </div>
      {food.notes && <p className="muted small">{food.notes}</p>}
      {food.warnings.length > 0 && (
        <p className="warning pre" style={{ marginTop: 8 }}>
          {food.warnings.join('\n')}
        </p>
      )}
      {error && <p className="error pre">{error}</p>}

      <h2>{start === monday(today()) ? 'This week' : weekText(start)}</h2>
      {uses.length === 0 && <p className="muted">Not in the plan.</p>}
      {uses.map((u) => (
        <Link
          key={`${u.date}-${u.meal?.meal_type}`}
          className="line"
          to={u.meal ? `/plan/${u.date}/${u.meal.meal_type}` : `/?day=${u.date}`}
        >
          <i className="mark" style={{ background: markColor(food) }} />
          <span>
            {u.meal ? u.meal.name : 'Top up'}
            <small>{longDay(u.date)}</small>
          </span>
          <span>{grams(u.grams)}</span>
        </Link>
      ))}
      {buy && (
        <Link className="line" to={`/shop?week=${start}`}>
          <i className="mark" />
          <span>On the shopping list</span>
          <span>{grams(buy.grams_to_buy)}</span>
        </Link>
      )}

      <h2>How often</h2>
      <RatingButtons rating={pref.rating} onRate={rateFood} />
      <div className="actions2" style={{ marginTop: 8 }}>
        <Link className="button" to={`/products/${id}`}>
          Does it fit my day?
        </Link>
        <Link className="button" to={`/kitchen/${id}/edit`}>
          Edit
        </Link>
      </div>

      {dishes.length > 0 && (
        <>
          <h2>
            {dishes.length} {dishes.length === 1 ? 'dish' : 'dishes'} with it
          </h2>
          {dishes.map((d) => (
            <DishCard key={d.id} dish={d} onRate={rateDish} />
          ))}
        </>
      )}
    </section>
  )
}
