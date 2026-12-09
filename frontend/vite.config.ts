import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 루트 .env의 VITE_* 만 읽는다(아키텍처 7장). /api → backend :8000 프록시(아키텍처 11장).
export default defineConfig({
  plugins: [react()],
  envDir: '..',
  server: { port: 5173, proxy: { '/api': 'http://localhost:8000' } },
});
