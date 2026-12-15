/**
 * Addresses of the E2E servers. Ports always come from environment variables
 * (PIANO.md §7 defaults): `MESTOLO_E2E_PORT` for the app (SPA + API) and
 * `MESTOLO_E2E_FIXTURE_PORT` for the static server of the import fixture pages.
 */
import path from 'node:path';
import { fileURLToPath } from 'node:url';

function portFromEnv(name: string, fallback: number): number {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  const port = Number(raw);
  if (!Number.isInteger(port) || port <= 0 || port > 65535) {
    throw new Error(`${name} must be a TCP port, got "${raw}"`);
  }
  return port;
}

export const E2E_PORT = portFromEnv('MESTOLO_E2E_PORT', 8765);
export const FIXTURE_PORT = portFromEnv('MESTOLO_E2E_FIXTURE_PORT', 8766);
/**
 * Second app server, with the Bring! credentials and the fake Bring! client (T43,
 * `MESTOLO_BRING_CLIENT=fake`): its own empty database. Default `MESTOLO_E2E_PORT + 2`,
 * so the port blocks of CLAUDE.md (18s00–18s04) need no new variable.
 */
export const BRING_E2E_PORT = portFromEnv('MESTOLO_E2E_BRING_PORT', E2E_PORT + 2);
/**
 * Third app server, with its own empty database: "Carica dati di esempio" (T53) shows
 * only with an empty recipe book. Default `MESTOLO_E2E_PORT + 3` (inside the port blocks).
 */
export const DEMO_E2E_PORT = portFromEnv('MESTOLO_E2E_DEMO_PORT', E2E_PORT + 3);

/**
 * Fourth app server, with the fake Bring! account and its own empty database: the typical
 * week (T60, FIX-17) loads the demo data and lives weeks of real use there, with no product
 * of the other specs. Default `MESTOLO_E2E_PORT + 4` (inside the port blocks).
 */
export const WEEK_E2E_PORT = portFromEnv('MESTOLO_E2E_WEEK_PORT', E2E_PORT + 4);

/** The app under test: the backend serving the compiled SPA and `/api`. */
export const APP_URL = `http://127.0.0.1:${E2E_PORT}`;
/** Static server of the hand-written fixture pages (`backend/tests/fixtures/pages/`). */
export const FIXTURE_URL = `http://127.0.0.1:${FIXTURE_PORT}`;
/** The app with the fake Bring! account (`e2e/bring.spec.ts`). */
export const BRING_APP_URL = `http://127.0.0.1:${BRING_E2E_PORT}`;
/** The app with an empty recipe book, for the demo data (`e2e/demo.spec.ts`). */
export const DEMO_APP_URL = `http://127.0.0.1:${DEMO_E2E_PORT}`;
/** The app of the typical week (`e2e/typical-week.spec.ts`). */
export const WEEK_APP_URL = `http://127.0.0.1:${WEEK_E2E_PORT}`;

/** Origins the browser may reach; every other request is aborted (see `test.ts`). */
export const ALLOWED_ORIGINS: ReadonlySet<string> = new Set(
  [E2E_PORT, FIXTURE_PORT, BRING_E2E_PORT, DEMO_E2E_PORT, WEEK_E2E_PORT].flatMap((port) => [
    `http://127.0.0.1:${port}`,
    `http://localhost:${port}`,
    `ws://127.0.0.1:${port}`,
    `ws://localhost:${port}`,
  ]),
);

/** True if the browser is allowed to load `url` (only the local E2E servers). */
export function isAllowedUrl(url: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  // Requests that never leave the browser (they are not routed anyway).
  if (['data:', 'blob:', 'about:'].includes(parsed.protocol)) return true;
  return ALLOWED_ORIGINS.has(parsed.origin);
}

const here = path.dirname(fileURLToPath(import.meta.url));
export const FRONTEND_DIR = path.resolve(here, '..', '..');
export const REPO_DIR = path.resolve(FRONTEND_DIR, '..');
/** Folder of the specs (`testDir` of the Playwright config). */
export const E2E_DIR = path.join(FRONTEND_DIR, 'e2e');
/** Hand-written fixture pages (import from a link, T12), shared with pytest and `scripts/flow_check`. */
export const FIXTURE_PAGES_DIR = path.join(REPO_DIR, 'backend', 'tests', 'fixtures', 'pages');
/** Screenshots written by the `screenshot` fixture (ignored by git, recreated by each run). */
export const SCREENSHOT_DIR = path.join(FRONTEND_DIR, 'screenshots');
