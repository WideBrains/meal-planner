// Entry point. HashRouter because GitHub Pages cannot rewrite unknown paths to index.html.
// Decisions: docs/decisions/0002-frontend-routing-github-pages.md, 0019-hosting-and-pwa.md
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import App from './App.jsx'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <HashRouter>
      <App />
    </HashRouter>
  </StrictMode>,
)

// Service worker for "Add to Home Screen" (decision 0019). Production only: in dev it would
// cache Vite's modules and hide edits. BASE_URL keeps it under /<repo>/ on GitHub Pages.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`).catch(() => {
      // Not fatal: the app works without it, it just isn't installable as a standalone app.
    })
  })
}
