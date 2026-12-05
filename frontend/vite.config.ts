import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: /api is proxied to the backend (default http://localhost:8000).
// Fixtures are read from ../fixtures, so the dev server may serve the repo root.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // MapLibre spawns a web worker from its own bundle; pre-bundling breaks the worker URL in dev.
  optimizeDeps: { exclude: ['maplibre-gl'] },
  server: {
    fs: { allow: ['..'] },
    proxy: {
      '/api': process.env.BACKEND_URL ?? 'http://localhost:8000',
    },
  },
})
