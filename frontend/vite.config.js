import { defineConfig } from 'vite'
export default defineConfig({
  build: {
    rollupOptions: {
      onwarn(warning, warn) {
        if (warning.code === 'MODULE_LEVEL_DIRECTIVE' && warning.message.includes('use client')) return
        warn(warning)
      },
    },
  },
  server: {
    proxy: {
      '/api': { target: process.env.API_TARGET || 'http://127.0.0.1:8000', rewrite: (p) => p.slice(4) },
    },
  },
})
