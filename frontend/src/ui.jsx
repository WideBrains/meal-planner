// Small pieces used by more than one page (decisions 0023, 0028).
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { grams, short } from './foods.js'

// Each meal keeps one colour on every page, so a colour always means the same meal (0028).
export const MEAL_COLOR = {
  breakfast: 'var(--breakfast)',
  lunch: 'var(--lunch)',
  dinner: 'var(--dinner)',
  snack: 'var(--snack)',
}

// Line icons, drawn on a 24 grid with the stroke of their parent's text colour.
const PATHS = {
  kcal: 'M12 3c1 3.5 5 5.5 5 10a5 5 0 0 1-10 0c0-2.5 1.5-4 2.5-5 .3 1.6 1 2.5 2 3 .5-3-.5-5.5.5-8z',
  protein: 'M6 7v10M18 7v10M3 10v4M21 10v4M6 12h12',
  carbs:
    'M12 21V8M12 9C10 8 9 6 9 4c2 0 3 1.5 3 3M12 9c2-1 3-3 3-5-2 0-3 1.5-3 3M12 15c-2-1-3.5-2.5-3.5-4.5 2 0 3.5 1.5 3.5 3M12 15c2-1 3.5-2.5 3.5-4.5-2 0-3.5 1.5-3.5 3',
  fat: 'M12 3.5s6 6.4 6 10.5a6 6 0 0 1-12 0c0-4.1 6-10.5 6-10.5z',
  heart: 'M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z',
  moon: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z',
  back: 'M15 5l-7 7 7 7',
  chevron: 'M9 5l7 7-7 7',
  plus: 'M12 5v14M5 12h14',
  gear: 'M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1',
  camera: 'M4 8h3l2-3h6l2 3h3v11H4zM12 16.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  leaf: 'M5 19c0-8 5-13 14-14-1 9-6 14-14 14zM5 19l7-7',
  pot: 'M4 10h16v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM2 10h2M20 10h2M9 6c0-1 1-1 1-2M14 6c0-1 1-1 1-2',
  filter: 'M4 6h16M7 12h10M10 18h4',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  close: 'M6 6l12 12M18 6L6 18',
}

export function Icon({ name, size = 20, width = 2, fill = 'none' }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={fill}
      stroke="currentColor"
      strokeWidth={width}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {name === 'gear' && <circle cx="12" cy="12" r="3" />}
      <path d={PATHS[name]} />
    </svg>
  )
}

const RATINGS = [
  ['more', 'More'],
  ['normal', 'Normal'],
  ['less', 'Less'],
]

// How often a dish or food comes up. "Never" is its own button (NeverButton), as it takes the
// thing out of the mix rather than tuning it.
export function RatingButtons({ rating, disabled, onRate }) {
  return (
    <div className="seg" role="group" aria-label="How often">
      {RATINGS.map(([r, text]) => (
        <button
          key={r}
          type="button"
          disabled={disabled}
          aria-pressed={rating === r || (r === 'normal' && !rating)}
          onClick={() => onRate(r)}
        >
          {text}
        </button>
      ))}
    </div>
  )
}

export function NeverButton({ rating, disabled, onRate, children = 'Never show this dish' }) {
  return (
    <button
      type="button"
      className="button outline-danger"
      disabled={disabled}
      onClick={() => onRate(rating === 'never' ? 'normal' : 'never')}
    >
      {rating === 'never' ? 'Bring it back' : children}
    </button>
  )
}

// One choice out of a few, as a row of pills. `options`: [value, label].
export function Choice({ options, value, onChange, label }) {
  return (
    <div className="chips" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" className="chip" aria-pressed={value === v} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  )
}

// A few tabs of one page, as one segmented control.
export function Segments({ options, value, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={value === v} onClick={() => onChange(v)}>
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

// Foods with their amounts, heaviest first, as list rows. `to` gives each food's page.
export function GoesIn({ items, to }) {
  return (
    <div className="group">
      {[...items]
        .sort((a, b) => b.grams - a.grams)
        .map((i) => {
          const row = (
            <>
              <span>{short(i.name)}</span>
              <b>{i.amount ?? grams(i.grams)}</b>
              {to && (
                <span className="chev">
                  <Icon name="chevron" size={16} />
                </span>
              )}
            </>
          )
          return to ? (
            <Link key={i.id} className="line" to={to(i)}>
              {row}
            </Link>
          ) : (
            <span key={i.id} className="line">
              {row}
            </span>
          )
        })}
    </div>
  )
}

// The steps, big enough to read while cooking, each with its number in a circle.
export function Method({ steps }) {
  if (!steps.length) return <p className="muted">Nothing to cook.</p>
  return (
    <ol className="method">
      {steps.map((s, i) => (
        <li key={i}>
          <span className="num">{i + 1}</span>
          <span>{s}</span>
        </li>
      ))}
    </ol>
  )
}

// Every macro with its icon, for coloured cards and lists. The icon colours are the ring's.
const PILL = [
  ['kcal', 'kcal', '', 'var(--ink)'],
  ['protein_g', 'protein', ' g', 'var(--protein)'],
  ['carbs_g', 'carbs', ' g', 'var(--carbs)'],
  ['fat_g', 'fat', ' g', 'var(--fat)'],
]
const ICON_OF = { kcal: 'kcal', protein_g: 'protein', carbs_g: 'carbs', fat_g: 'fat' }

export function Macros({ of }) {
  return (
    <p className="macros">
      {PILL.map(([k, name, unit, color]) => (
        <span key={k}>
          <i style={{ color }}>
            <Icon name={ICON_OF[k]} size={13} width={2.4} />
          </i>
          {Math.round(of[k])}
          {unit || ' kcal'}
          <span className="sr"> {unit ? name : ''}</span>
        </span>
      ))}
    </p>
  )
}

// kcal per gram. The slices are shares of calories, as that's what a day runs out of.
const PARTS = [
  ['protein_g', 'Protein', 4, 'var(--protein)'],
  ['carbs_g', 'Carbs', 4, 'var(--carbs)'],
  ['fat_g', 'Fat', 9, 'var(--fat)'],
]

// The macro ring with its legend: a day, a meal, a recipe or 100 g of a food. `goal` adds
// "of N kcal" under the total and "/ N" after protein, for a day.
export function MacroRing({ of, goal }) {
  const r = 46
  const around = 2 * Math.PI * r
  const total = PARTS.reduce((sum, [k, , per]) => sum + of[k] * per, 0) || 1
  let before = 0
  return (
    <section className="ring" aria-label="Macros">
      <svg viewBox="0 0 112 112" aria-hidden="true">
        {PARTS.map(([k, , per, color]) => {
          const part = (of[k] * per) / total
          const start = before
          before += part
          // 4 units shorter than its share, so there is a gap between slices.
          return (
            <circle
              key={k}
              cx="56"
              cy="56"
              r={r}
              stroke={color}
              strokeDasharray={`${Math.max(0, part * around - 4)} ${around}`}
              strokeDashoffset={-start * around}
              transform="rotate(-90 56 56)"
            />
          )
        })}
      </svg>
      <p className="ring-total">
        <b>{Math.round(of.kcal).toLocaleString('en-IN')}</b>
        {goal ? `of ${goal.kcal.toLocaleString('en-IN')} kcal` : 'kcal'}
      </p>
      <dl>
        {PARTS.map(([k, name, , color]) => (
          <div key={k}>
            <i style={{ background: color }} />
            <dt>{name}</dt>
            <dd>{Math.round(of[k])} g</dd>
            {goal && <span className="of">{k === 'protein_g' ? `/ ${goal.protein_g}` : ''}</span>}
          </div>
        ))}
      </dl>
    </section>
  )
}

// The round button at the top left of every inner page.
export function Back({ label = 'Back' }) {
  const navigate = useNavigate()
  return (
    <button type="button" className="round" aria-label={label} onClick={() => navigate(-1)}>
      <Icon name="back" />
    </button>
  )
}

// Back on the left, an optional pill on the right.
export function TopBar({ back = 'Back', children }) {
  return (
    <div className="topbar">
      <Back label={back} />
      {children && <div className="actions">{children}</div>}
    </div>
  )
}

// The heart on a dish: a mark for me, it doesn't change how often the dish comes up (0028).
export function Heart({ on, disabled, onToggle, label }) {
  return (
    <button
      type="button"
      className="heart"
      aria-pressed={on}
      aria-label={label}
      disabled={disabled}
      onClick={(e) => {
        e.preventDefault() // the heart sits inside a link to the meal
        e.stopPropagation()
        onToggle(!on)
      }}
    >
      <Icon name="heart" fill={on ? 'currentColor' : 'none'} />
    </button>
  )
}

// True once `on` has lasted longer than an awake server takes: it is probably starting (0032).
const SLOW_MS = 1500
export function useSlow(on) {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    setSlow(false)
    if (!on) return
    const timer = setTimeout(() => setSlow(true), SLOW_MS)
    return () => clearTimeout(timer)
  }, [on])
  return slow
}

// Only seen when the phone has no copy yet (0033).
export function Loading() {
  return <>{useSlow(true) ? 'The server is starting. This can take a minute…' : 'Loading…'}</>
}
