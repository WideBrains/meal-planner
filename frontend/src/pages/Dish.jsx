// One dish of the dish book (decision 0028): the meal page's layout, with only what a dish has.
// A dish has no grams of its own (the planner sets them each day, 0022), so there are no macros
// here, only its foods, its steps and how often it should come up.
import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { apiGet, apiSend } from '../api.js'
import { short } from '../foods.js'
import { Heart, MEAL_COLOR, Method, NeverButton, RatingButtons, TopBar } from '../ui.jsx'

export default function Dish() {
  const id = Number(useParams().id)
  const [dish, setDish] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    apiGet('/dishes') // no single-dish endpoint; the book is small
      .then((all) => {
        const d = all.find((x) => x.id === id)
        if (!d) throw new Error('This dish is no longer in the book.')
        setDish(d)
      })
      .catch((e) => setError(e.message))
  }, [id])

  async function save(path, body, change) {
    setBusy(true)
    setError(null)
    try {
      await apiSend('PUT', `/dishes/${id}/${path}`, body)
      setDish((d) => ({ ...d, ...change }))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  const rate = (rating) => save('rating', { rating }, { rating })
  const like = (favourite) => save('favourite', { favourite }, { favourite })

  if (!dish) {
    return (
      <section>
        <TopBar />
        {error ? <p className="error pre">{error}</p> : <p>Loading…</p>}
      </section>
    )
  }
  return (
    <section>
      <TopBar />
      <div className="card tone hero" style={{ '--c': MEAL_COLOR[dish.meal_types[0]] }}>
        <div className="hero-head">
          <p className="label">For {dish.meal_types.join(' or ')}</p>
          <Heart on={dish.favourite} disabled={busy} label={`Like ${dish.name}`} onToggle={like} />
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
      <RatingButtons rating={dish.rating} disabled={busy} onRate={rate} />
      <NeverButton rating={dish.rating} disabled={busy} onRate={rate} />
    </section>
  )
}
