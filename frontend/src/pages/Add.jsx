// The + button: everything that brings something new into the app (decision 0023).
import { Link } from 'react-router-dom'

const WAYS = [
  ['/judge', 'Scan a label', 'See if a packaged product is worth it, then if it fits your day'],
  ['/import', 'Paste a recipe', 'A blog or YouTube link, or an Instagram caption'],
  ['/ingredients/new', 'Add a food', 'The planner gets dishes for it by itself'],
  ['/solver', 'Build a meal', 'Pick the limits and get meals with exact grams'],
]

export default function Add() {
  return (
    <section>
      <h1 style={{ marginBottom: 18 }}>Add</h1>
      {WAYS.map(([to, title, text]) => (
        <Link key={to} className="card" to={to}>
          <strong className="dish-name">{title}</strong>
          <div className="muted small">{text}</div>
        </Link>
      ))}
    </section>
  )
}
