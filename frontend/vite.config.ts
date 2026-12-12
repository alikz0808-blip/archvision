import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

declare const process: { env: Record<string, string | undefined> }

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    // API_PROXY=https://… — проверить интерфейс на данных живого сайта, когда локальный сервер не запускается
    proxy: { '/api': { target: process.env.API_PROXY || 'http://127.0.0.1:8000', changeOrigin: true } },
  },
})
