import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { viteSingleFile } from 'vite-plugin-singlefile'

// One web app, built two ways.
//   npm run dev                http://localhost:5173, with /api passed on to the server on port 8790
//   npm run build              dist/, which the server serves itself (the live version, and the mock started with mock/start.bat)
//   npm run build:standalone   dist-standalone/index.html, one file that carries the server inside the page.
//                              mock/build/build_demo.py adds the sample hospitals to it and writes mock/platform.html.
export default defineConfig(({ mode }) => ({
  base: './',
  plugins: [react(), ...(mode === 'standalone' ? [viteSingleFile()] : [])],
  server: { proxy: { '/api': 'http://localhost:8790' } },
  build: mode === 'standalone'
    ? { outDir: 'dist-standalone', assetsInlineLimit: 100_000_000, chunkSizeWarningLimit: 8000 }
    : { outDir: 'dist', chunkSizeWarningLimit: 1500 },
}))
