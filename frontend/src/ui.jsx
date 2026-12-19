// Small pieces used by more than one page (decision 0023).
import { useNavigate } from 'react-router-dom'
import { cap, foodStyle, short } from './foods.js'

const RATINGS = ['more', 'less', 'never']

// Tapping the active button again goes back to normal.
export function RatingButtons({ rating, disabled, onRate }) {
  return (
    <div className="actions3">
      {RATINGS.map((r) => (
        <button
          key={r}
          type="button"
          className="button"
          disabled={disabled}
          aria-pressed={rating === r}
          onClick={() => onRate(rating === r ? 'normal' : r)}
        >
          {cap(r)}
        </button>
      ))}
    </div>
  )
}

// One choice out of a few, as a row of tiles. `options`: [value, label].
export function Choice({ options, value, onChange, label }) {
  return (
    <div className="chips" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button
          key={v}
          type="button"
          className="chip"
          aria-pressed={value === v}
          onClick={() => onChange(v)}
        >
          {text}
        </button>
      ))}
    </div>
  )
}

// name, bar, amount. `share` is 0-1 of the longest bar. Pass `color` for a food's own colour.
export function Bar({ name, share, color, children }) {
  return (
    <div className="bar">
      <span>{name}</span>
      <i style={{ width: `${Math.max(3, share * 100)}%`, background: color ?? 'var(--muted)' }} />
      <span>{children}</span>
    </div>
  )
}

export function Back({ children = 'Back' }) {
  const navigate = useNavigate()
  return (
    <button type="button" className="back" onClick={() => navigate(-1)}>
      ‹ {children}
    </button>
  )
}

// A dish from the book, with its steps folded away.
export function DishCard({ dish, onRate }) {
  return (
    <details className="dish">
      <summary>
        <i className="mark" style={{ background: foodStyle(dish.base).background }} />
        <span>
          <strong>{dish.name}</strong>
          <small>{dish.ingredients.map(short).join(', ')}</small>
        </span>
      </summary>
      <p className="muted small">For {dish.meal_types.join(' or ')}</p>
      <ol className="steps">
        {dish.steps.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
      <RatingButtons rating={dish.rating} onRate={(r) => onRate(dish, r)} />
    </details>
  )
}
