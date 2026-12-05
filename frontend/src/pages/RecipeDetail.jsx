// One saved recipe: ingredients with raw/dry grams, totals, prep time and steps.
// RecipeView is shared with the Solver page, which shows an unsaved draft the same way.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiGet } from '../api.js'

// `items`: [{id, name, grams}]; `totals`: as returned by the API (computed in code, never by
// the LLM). `showNumbers={false}` hides grams and totals where the candidate card above
// already shows them (Solver draft).
export function RecipeView({
  name,
  mealType,
  prepMinutes,
  items,
  totals,
  steps,
  showNumbers = true,
}) {
  return (
    <>
      <div className="row-head">
        <strong className="recipe-name">{name}</strong>
        <span className="badge">{mealType}</span>
      </div>
      <p className="muted small">
        1 serving · {prepMinutes} min · raw/dry grams
      </p>
      {showNumbers && (
        <>
          <table className="portions">
            <tbody>
              {items.map((p) => (
                <tr key={p.id}>
                  <td>{p.name}</td>
                  <td className="num">
                    <b>{p.grams} g</b>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="metrics">
            <span>
              <b>{totals.kcal}</b> kcal
            </span>
            <span>
              <b>{totals.protein_g}</b> g P
            </span>
            <span>
              <b>₹{totals.cost_inr}</b>
            </span>
          </div>
          <div className="muted small">
            carbs {totals.carbs_g} g · fat {totals.fat_g} g · fibre {totals.fibre_g} g
          </div>
        </>
      )}
      {steps.length === 0 && (
        <p className="muted small">No steps yet: the weekly menu generated this meal.</p>
      )}
      <ol className="steps">
        {steps.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ol>
    </>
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

  return (
    <section>
      <Link to="/recipes" className="muted small">
        ← Recipes
      </Link>
      {error && <p className="error pre">{error}</p>}
      {!error && !recipe && <p>Loading…</p>}
      {recipe && (
        <div className="card recipe">
          <RecipeView
            name={recipe.name}
            mealType={recipe.meal_type}
            prepMinutes={recipe.prep_minutes}
            items={recipe.items}
            totals={recipe.totals}
            steps={recipe.steps}
          />
        </div>
      )}
    </section>
  )
}
