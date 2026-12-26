// One food and everything it touches (decisions 0023, 0028): what it gives, when I'm eating it in
// the week I came from (or this one), how much I'm buying, and the dishes that use it.
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { ROLES, longDay, monday, short, today, usesOf, weekText } from '../foods.js'
import { Icon, MEAL_COLOR, NeverButton, RatingButtons, TopBar } from '../ui.jsx'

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

  if (!data) {
    return (
      <section>
        <TopBar />
        {error ? <p className="error pre">{error}</p> : <p>Loading…</p>}
      </section>
    )
  }
  const { food, pref, uses, buy, dishes } = data
  const role = ROLES.find(([v]) => v === food.role)?.[1]
  const tiles = [
    ['kcal', 'Calories', 'kcal', '', 'var(--ink)'],
    ['protein_g', 'Protein', 'protein', ' g', 'var(--protein)'],
    ['carbs_g', 'Carbs', 'carbs', ' g', 'var(--carbs)'],
    ['fat_g', 'Fat', 'fat', ' g', 'var(--fat)'],
  ]

  return (
    <section>
      <TopBar>
        <Link className="pill" to={`/kitchen/${id}/edit`}>
          Edit
        </Link>
      </TopBar>
      <h1 className="page-title">{short(food.name)}</h1>
      <p>
        {food.category === 'protein' ? 'A protein. ' : ''}
        {role}. In {food.per}:
      </p>
      <div className="tiles">
        {tiles.map(([k, name, icon, unit, color]) => (
          <div key={k}>
            <i style={{ color }}>
              <Icon name={icon} size={16} />
            </i>
            {name}
            <b>
              {Math.round(food[k] * 10) / 10}
              {unit}
            </b>
          </div>
        ))}
      </div>
      {food.notes && <p className="muted small">{food.notes}</p>}
      {food.warnings.length > 0 && <p className="warning pre">{food.warnings.join('\n')}</p>}
      {error && <p className="error pre">{error}</p>}

      <h2>{start === monday(today()) ? 'This week' : weekText(start)}</h2>
      {uses.length === 0 && <p className="card muted">Not in the plan.</p>}
      {uses.length > 0 && (
        <div className="group">
          {uses.map((u) => (
            <Link
              key={`${u.date}-${u.meal?.meal_type}`}
              className="line"
              to={u.meal ? `/plan/${u.date}/${u.meal.meal_type}` : `/?day=${u.date}`}
            >
              <i className="dot" style={{ '--c': MEAL_COLOR[u.meal?.meal_type ?? 'snack'] }} />
              <span>
                {u.meal ? u.meal.name : 'Top up'}
                <small>{longDay(u.date)}</small>
              </span>
              <b>{u.amount}</b>
            </Link>
          ))}
        </div>
      )}
      {buy && (
        <Link
          className="card tone meal"
          style={{ '--c': 'var(--cream)', marginTop: 12 }}
          to={`/shop?week=${start}`}
        >
          <div className="hero-head" style={{ alignItems: 'center' }}>
            <div>
              <p className="label">Buy this week</p>
              <h2>{buy.amount_to_buy}</h2>
            </div>
            <span className="heart" aria-hidden="true" style={{ color: 'var(--ink)' }}>
              <Icon name="chevron" />
            </span>
          </div>
        </Link>
      )}

      <h2>How often</h2>
      <RatingButtons rating={pref.rating} onRate={rateFood} />
      <NeverButton rating={pref.rating} onRate={rateFood}>
        Never use this food
      </NeverButton>
      <div className="group" style={{ marginTop: 12 }}>
        <Link className="line" to={`/products/${id}`}>
          <span>Does it fit my day?</span>
          <span className="chev">
            <Icon name="chevron" size={16} />
          </span>
        </Link>
      </div>

      {dishes.length > 0 && (
        <>
          <h2>
            {dishes.length} {dishes.length === 1 ? 'dish' : 'dishes'} with it
          </h2>
          <div className="group">
            {dishes.map((d) => (
              <Link key={d.id} className="line" to={`/dishes/${d.id}`}>
                <span>
                  {d.name}
                  {d.rating === 'never' && <small>Removed</small>}
                </span>
                <span className="chev">
                  <Icon name="chevron" size={16} />
                </span>
              </Link>
            ))}
          </div>
        </>
      )}
    </section>
  )
}
