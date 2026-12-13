import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ command, mode }) => {
  if (command === 'build' && process.env.VERCEL_ENV === 'production') {
    const apiOrigin = loadEnv(mode, process.cwd(), 'VITE_').VITE_API_BASE_URL?.trim();
    if (!/^https:\/\/(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+\/?$/i.test(apiOrigin ?? '')) {
      throw new Error('Set VITE_API_BASE_URL to the backend HTTPS origin without /api before building for Vercel.');
    }
  }
  return {
    plugins: [react(), tailwindcss()],
    server: { host: '127.0.0.1', port: 5173, strictPort: true },
    preview: { host: '127.0.0.1', port: 4173, strictPort: true },
  };
});
