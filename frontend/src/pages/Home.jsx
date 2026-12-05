// Phase 0 home page: proves the frontend can reach the API by showing the ingredient count.
import { useEffect, useState } from 'react'
import { apiGet } from '../api.js'

export default function Home() {
  const [count, setCount] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiGet('/ingredients')
      .then((rows) => setCount(rows.length))
      .catch((e) => setError(e.message))
  }, [])

  return (
    <section className="card">
      <h1>Ingredients</h1>
      {error && <p className="error">Could not reach the API: {error}</p>}
      {!error && count === null && <p>Loading…</p>}
      {count !== null && (
        <p className="big">
          <strong>{count}</strong> ingredients
        </p>
      )}
    </section>
  )
}
