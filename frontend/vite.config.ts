import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  build: { assetsInlineLimit: 0 },
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8430' } },
})
