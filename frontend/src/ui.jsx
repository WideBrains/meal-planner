// Small pieces used by more than one page (decision 0023).
import { Link, useNavigate } from 'react-router-dom'
import { grams, short } from './foods.js'

const RATINGS = [
  ['more', 'More'],
  ['less', 'Less'],
  ['never', 'Remove'],
]

// Tapping the active button again goes back to normal.
export function RatingButtons({ rating, disabled, onRate }) {
  return (
    <div className="mini">
      {RATINGS.map(([r, text]) => (
        <button
          key={r}
          type="button"
          disabled={disabled}
          aria-pressed={rating === r}
          onClick={() => onRate(rating === r ? 'normal' : r)}
        >
          {r === 'never' && rating === r ? 'Removed' : text}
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

// name, bar, amount. `share` is 0-1 of the longest bar.
export function Bar({ name, share, children }) {
  return (
    <div className="bar">
      <span>{name}</span>
      <i style={{ width: `${Math.max(3, share * 100)}%` }} />
      <span>{children}</span>
    </div>
  )
}

// Foods with their grams, heaviest first. `to` gives each food's page; without it, plain text.
export function GoesIn({ items, to }) {
  return (
    <div className="goes-in">
      {[...items]
        .sort((a, b) => b.grams - a.grams)
        .map((i) => {
          const row = (
            <>
              <span>{short(i.name)}</span>
              <b>{grams(i.grams)}</b>
            </>
          )
          return to ? (
            <Link key={i.id} to={to(i)}>
              {row}
            </Link>
          ) : (
            <span key={i.id} className="item">
              {row}
            </span>
          )
        })}
    </div>
  )
}

// The steps, big enough to read while cooking.
export function Method({ steps }) {
  if (!steps.length) return <p className="muted">Nothing to cook.</p>
  return (
    <ol className="method">
      {steps.map((s, i) => (
        <li key={i}>{s}</li>
      ))}
    </ol>
  )
}

// Macros as one line, for cards and lists.
export function Macros({ of }) {
  return (
    <p className="macros">
      <span>
        <b>{Math.round(of.protein_g)} g</b> protein
      </span>
      <span>
        <b>{Math.round(of.carbs_g)} g</b> carbs
      </span>
      <span>
        <b>{Math.round(of.fat_g)} g</b> fat
      </span>
      <span>
        <b>{Math.round(of.kcal)}</b> kcal
      </span>
    </p>
  )
}

// kcal per gram. The slices are shares of calories, as that's what a day runs out of.
const PARTS = [
  ['protein_g', 'Protein', 4, 'var(--accent)'],
  ['carbs_g', 'Carbs', 4, 'var(--carbs)'],
  ['fat_g', 'Fat', 9, 'var(--fat)'],
]

// The macro ring with its legend: a day, a meal, a recipe or 100 g of a food.
export function MacroRing({ of }) {
  const r = 56
  const around = 2 * Math.PI * r
  const total = PARTS.reduce((sum, [k, , per]) => sum + of[k] * per, 0) || 1
  let before = 0
  return (
    <div className="ring">
      <svg viewBox="0 0 132 132" aria-hidden="true">
        {PARTS.map(([k, , per, color]) => {
          const part = (of[k] * per) / total
          const start = before
          before += part
          // 3 units shorter than its share, so there is a gap between slices.
          return (
            <circle
              key={k}
              cx="66"
              cy="66"
              r={r}
              stroke={color}
              strokeDasharray={`${Math.max(0, part * around - 3)} ${around}`}
              strokeDashoffset={-start * around}
              transform="rotate(-90 66 66)"
            />
          )
        })}
      </svg>
      <p className="ring-total">
        <b>{Math.round(of.kcal)}</b>
        kcal
      </p>
      <dl>
        {PARTS.map(([k, name, , color]) => (
          <div key={k}>
            <i style={{ background: color }} />
            <dt>{name}</dt>
            <dd>{Math.round(of[k])} g</dd>
          </div>
        ))}
      </dl>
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
