// One dish of the dish book (decision 0028): the meal page's layout, with only what a dish has.
// A dish has no grams of its own (the planner sets them each day, 0022), so there are no macros
// here, only its foods, its steps and how often it should come up.
import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { short } from '../foods.js'
import { setDish, useSaved } from '../saved.js'
import { Heart, Loading, MEAL_COLOR, Method, NeverButton, RatingButtons, TopBar } from '../ui.jsx'

export default function Dish() {
  const id = Number(useParams().id)
  const { data: dishes, error: loadError, loaded } = useSaved('/dishes') // no single-dish endpoint; the book is small
  const [error, setError] = useState(null)
  const dish = dishes?.find((d) => d.id === id)

  async function set(key, value) {
    setError(null)
    try {
      await setDish(id, key, value, dish[key])
    } catch (e) {
      setError(e.message)
    }
  }
  const rate = (rating) => set('rating', rating)
  const like = (favourite) => set('favourite', favourite)

  if (!dish) {
    return (
      <section>
        <TopBar />
        {loadError ? (
          <p className="error pre">{loadError}</p>
        ) : (
          <p>{loaded ? 'This dish is no longer in the book.' : <Loading />}</p>
        )}
      </section>
    )
  }
  return (
    <section>
      <TopBar />
      <div className="card tone hero" style={{ '--c': MEAL_COLOR[dish.meal_types[0]] }}>
        <div className="hero-head">
          <p className="label">For {dish.meal_types.join(' or ')}</p>
          <Heart on={dish.favourite} label={`Like ${dish.name}`} onToggle={like} />
        </div>
        <h1>{dish.name}</h1>
      </div>
      {error && <p className="error pre">{error}</p>}

      <h2>How to make it</h2>
      <Method steps={dish.steps} />

      <h2>
        What goes in<small>The planner sets the amounts for each day</small>
      </h2>
      <div className="group">
        {dish.ingredients.map((name) => (
          <span key={name} className="line">
            <span>{short(name)}</span>
            {name === dish.base && <span className="muted small">Base</span>}
          </span>
        ))}
      </div>

      <h2>How often should it come up</h2>
      <RatingButtons rating={dish.rating} onRate={rate} />
      <NeverButton rating={dish.rating} onRate={rate} />
    </section>
  )
}
