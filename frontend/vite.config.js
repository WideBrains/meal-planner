// Vite config. VITE_BASE sets the public base path so the same build works at "/" locally
// and at "/<repo>/" on GitHub Pages. Decision: docs/decisions/0002-frontend-routing-github-pages.md
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd())
  return {
    base: env.VITE_BASE || '/',
    plugins: [react()],
    // Shown in Settings, so I can tell which version the phone has.
    define: { __BUILT__: JSON.stringify(new Date().toISOString()) },
  }
})
