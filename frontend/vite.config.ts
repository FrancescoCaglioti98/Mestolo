import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// Ports always come from environment variables (PIANO.md §2): the owner's
// machine already runs services on 8080 and 5173. Defaults follow PIANO.md §7.
function portFromEnv(name: string, fallback: number): number {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  const port = Number(raw);
  if (!Number.isInteger(port) || port <= 0 || port > 65535) {
    throw new Error(`${name} must be a TCP port, got "${raw}"`);
  }
  return port;
}

const apiPort = portFromEnv('MESTOLO_DEV_API_PORT', 8000);
const webPort = portFromEnv('MESTOLO_DEV_WEB_PORT', 5173);

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: webPort,
    strictPort: true,
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: false,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    // e2e/support/*.test.ts: unit tests of the pure E2E helpers (data registry, tap log).
    include: ['src/**/*.test.{ts,tsx}', 'eslint-rules/**/*.test.js', 'e2e/support/**/*.test.ts'],
    restoreMocks: true,
  },
});
