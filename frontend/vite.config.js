import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Local dev: the app calls a relative `/api/...` and the dev server forwards it
// to the backend, so no VITE_API_URL and no CORS setup are needed.
// Override the target with VITE_DEV_API_URL when the API runs elsewhere.
const devApiTarget = process.env.VITE_DEV_API_URL || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: '127.0.0.1',
    proxy: {
      '/api': { target: devApiTarget, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.js'],
  },
});
