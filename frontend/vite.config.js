import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

const BACKEND = process.env.BACKEND_URL || 'http://127.0.0.1:5000';

export default defineConfig({
  plugins: [vue()],

  server: {
    port: 5173,
    proxy: { '/api': BACKEND, '/data': BACKEND },
  },

  build: { outDir: 'dist', emptyOutDir: true },
});
