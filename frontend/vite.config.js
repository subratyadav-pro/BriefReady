import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const apiOrigin = env.VITE_API_BASE_URL?.trim();
  const demoOnly = env.VITE_OFFLINE_DEMO === 'true';
  if (command === 'build' && demoOnly && apiOrigin) {
    throw new Error('Remove VITE_API_BASE_URL before building the offline demonstration.');
  }
  if (command === 'build' && process.env.VERCEL_ENV === 'production' && !demoOnly) {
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
