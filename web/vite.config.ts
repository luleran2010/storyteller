import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'
import { mockApi } from './mock/plugin.ts'

// `vite` proxies /api to the FastAPI server; `vite --mode mock` serves recorded fixtures instead (plan 8: mock API).
export default defineConfig(({ mode }) => ({
  plugins: [vue(), ...(mode === 'mock' ? [mockApi()] : [])],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: mode === 'mock' ? 5174 : 5173,
    strictPort: true,
    // API=http://127.0.0.1:8010 npm run dev -- --port 5175 when another checkout already uses 8000/5173
    proxy: mode === 'mock' ? undefined : { '/api': { target: process.env.API ?? 'http://127.0.0.1:8000', changeOrigin: false } },
  },
  test: { environment: 'jsdom', include: ['tests/unit/**/*.test.ts'] },
}))
