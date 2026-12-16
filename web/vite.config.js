import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    copyPublicDir: false,
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/fonts': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/ws': {
        target: 'ws://localhost:8000',
        ws: true
      }
    }
  },
  preview: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/fonts': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/backgrounds': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/phone-wallpapers': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/patterns': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/favicon.ico': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/favicon.svg': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/manifest.webmanifest': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/sw.js': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/icon-192.png': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/icon-512.png': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/ws': {
        target: 'ws://localhost:8000',
        ws: true
      }
    }
  }
})
