// The + button: everything that brings something new into the app (decisions 0023, 0028).
// Four large cards, each in its own colour, so the four ways are told apart at a glance.
import { Link } from 'react-router-dom'
import { Icon } from '../ui.jsx'

const WAYS = [
  [
    '/judge',
    'Scan a label',
    'See if a packaged product is worth it, then if it fits your day',
    'camera',
    'var(--lunch)',
  ],
  [
    '/import',
    'Paste a recipe',
    'A blog or YouTube link, or an Instagram caption',
    'link',
    'var(--breakfast)',
  ],
  ['/ingredients/new', 'Add a food', 'The planner gets dishes for it by itself', 'leaf', 'var(--dinner)'],
  ['/solver', 'Build a meal', 'Pick the limits and get meals with exact grams', 'pot', 'var(--snack)'],
]

export default function Add() {
  return (
    <section>
      <h1 className="page-title" style={{ marginBottom: 18 }}>
        Add
      </h1>
      <div className="ways">
        {WAYS.map(([to, title, text, icon, colour]) => (
          <Link key={to} className="tone" style={{ '--c': colour }} to={to}>
            <span className="icon">
              <Icon name={icon} size={22} />
            </span>
            <span>
              <strong>{title}</strong>
              <span className="small">{text}</span>
            </span>
          </Link>
        ))}
      </div>
    </section>
  )
}
