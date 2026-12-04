import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// En dev, l'API FastAPI tourne sur le port 8765 (voir backend/stock_screener/config.py).
export default defineConfig({
  plugins: [svelte()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8765',
    },
  },
})
