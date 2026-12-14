/**
 * Smoke test: the dedicated server serves the compiled SPA and the real backend, the
 * shell opens on "Oggi" and reads the settings from `/api/settings` (no mocked fetch),
 * deep links fall back to the SPA, and in-app links navigate on the client.
 * Read-only: it runs on both projects (mobile and desktop).
 */
import { t } from './support/i18n';
import { navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

test('la shell si apre su Oggi e legge le impostazioni dal backend vero', async ({ page }) => {
  const settings = page.waitForResponse((resp) => new URL(resp.url()).pathname === '/api/settings');
  await openApp(page, '/');
  const resp = await settings;
  expect(resp.status()).toBe(200);
  expect(await resp.json()).toMatchObject({ language: 'it', bring_available: false });

  await expect(page.getByRole('heading', { level: 1, name: t('common:nav.today') })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'it');
});

test('un deep link riceve la SPA e un link interno naviga lato client', async ({ page }) => {
  await openApp(page, '/ricette/inesistente');
  await expect(page.getByRole('heading', { name: t('common:notFound.title') })).toBeVisible();

  await navigateByLink(page, t('common:notFound.backHome'), '/');
  await expect(page.getByRole('heading', { level: 1, name: t('common:nav.today') })).toBeVisible();
});

test('l’API risponde in JSON e i percorsi /api sconosciuti non sono la SPA', async ({ request }) => {
  const health = await request.get('/api/health');
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: 'ok' });

  const missing = await request.get('/api/non-esiste');
  expect(missing.status()).toBe(404);
  expect(missing.headers()['content-type']).toContain('application/json');
  expect(await missing.json()).toEqual({ detail: 'Not Found' });
});

/**
 * The web manifest of the installation on Android Chrome (PIANO.md §2, §4.13, D7; T60):
 * linked by the page, served with its content type, parsed by Chrome without errors, with
 * the 192 and 512 px icons. Chrome's full installability check needs the complete Chromium
 * in a normal profile (the headless shell of the E2E always answers "no error"): it runs in
 * `make lighthouse` (`scripts/lighthouse/run.mjs`).
 */
test('il manifest per installare l’app: collegato, valido, con le icone', async ({ page, request }) => {
  await openApp(page, '/');
  const cdp = await page.context().newCDPSession(page);
  const manifest = await cdp.send('Page.getAppManifest');
  expect(new URL(manifest.url).pathname).toBe('/manifest.webmanifest');
  expect(manifest.errors).toEqual([]);

  const served = await request.get('/manifest.webmanifest');
  expect(served.headers()['content-type']).toContain('application/manifest+json');
  const { icons, display, start_url: startUrl } = (await served.json()) as {
    icons: { src: string; sizes: string }[];
    display: string;
    start_url: string;
  };
  expect({ display, startUrl }).toEqual({ display: 'standalone', startUrl: '/' });
  for (const icon of icons) {
    const image = await request.get(icon.src);
    expect(image.status(), icon.src).toBe(200);
    expect(image.headers()['content-type']).toBe('image/png');
  }
  expect(icons.map((icon) => icon.sizes)).toEqual(expect.arrayContaining(['192x192', '512x512']));
});
