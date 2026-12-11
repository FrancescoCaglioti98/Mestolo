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
