import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const apiProxy = {
  target: process.env.GLUCOTWIN_API_PROXY_TARGET || 'https://api.92-6-26-54.sslip.io',
  changeOrigin: true,
};

export default defineConfig({
  plugins: [react],
  server: { proxy: { '/api': apiProxy } },
  preview: { proxy: { '/api': apiProxy } },
});
