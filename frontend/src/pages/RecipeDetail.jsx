// One saved recipe: foods with raw/dry grams, totals, prep time and steps.
// Steps is shared with the meal builder, which shows an unsaved draft the same way.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiGet } from '../api.js'
import { cap, foodStyle, grams, markColor, rupees, short } from '../foods.js'
import { Back, Bar } from '../ui.jsx'

export function Steps({ steps }) {
  if (steps.length === 0) return <p className="muted">Nothing to cook.</p>
  return (
    <ol className="steps">
      {steps.map((s, i) => (
        <li key={i}>{s}</li>
      ))}
    </ol>
  )
}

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
  const items = [...recipe.items].sort((a, b) => b.grams - a.grams)
  // The heaviest protein gives the recipe its colour.
  const main = items.find((i) => i.category === 'protein')
  const t = recipe.totals
  return (
    <section>
      <Back />
      <div className="hero" style={foodStyle(main?.name)}>
        <h1>{recipe.name}</h1>
        <p>
          {cap(recipe.meal_type)}
          {recipe.prep_minutes > 0 && `, ${recipe.prep_minutes} min`}
        </p>
      </div>
      <div className="stats">
        <div>
          <b>{Math.round(t.protein_g)} g</b>protein
        </div>
        <div>
          <b>{Math.round(t.kcal)}</b>kcal
        </div>
        <div>
          <b>{rupees(t.cost_inr)}</b>cost
        </div>
      </div>
      <p className="muted small">
        Carbs {t.carbs_g} g, fat {t.fat_g} g, fibre {t.fibre_g} g
      </p>
      <h2>What goes in</h2>
      {items.map((i) => (
        <Link key={i.id} to={`/kitchen/${i.id}`} style={{ textDecoration: 'none' }}>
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
      <h2>How to make it</h2>
      <Steps steps={recipe.steps} />
    </section>
  )
}
