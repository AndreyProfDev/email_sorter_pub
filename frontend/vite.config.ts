import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// `changeOrigin` stays false so the proxied `Host` is still `localhost:5173`, which matches the page's
// `Origin` and passes the server's Host/Origin guard.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
});
