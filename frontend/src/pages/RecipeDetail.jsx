// One saved recipe (decision 0028): the meal page's look, with its saved totals, steps and grams.
import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { apiGet } from '../api.js'
import { cap } from '../foods.js'
import { Back, GoesIn, MEAL_COLOR, Macros, Method } from '../ui.jsx'

export default function RecipeDetail() {
  const { id } = useParams()
  const [recipe, setRecipe] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiGet(`/recipes/${id}`)
      .then(setRecipe)
      .catch((e) => setError(e.message))
  }, [id])

  if (!recipe) {
    return (
      <section>
        <Back />
        {error ? <p className="error pre">{error}</p> : <p>Loading…</p>}
      </section>
    )
  }
  const t = recipe.totals
  return (
    <section>
      <Back />
      <div className="card tone hero" style={{ '--c': MEAL_COLOR[recipe.meal_type] }}>
        <p className="label">
          {cap(recipe.meal_type)}
          {recipe.prep_minutes > 0 && `, ${recipe.prep_minutes} min`}
        </p>
        <h1>{recipe.name}</h1>
        <Macros of={t} />
      </div>
      <h2>How to make it</h2>
      <Method steps={recipe.steps} />
      <h2>
        What goes in<small>Raw or dry weight, one serving</small>
      </h2>
      <GoesIn items={recipe.items} to={(i) => `/kitchen/${i.id}`} />
    </section>
  )
}
