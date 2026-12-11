/**
 * Proof that the browser cannot reach external hosts during the E2E tests
 * (PIANO.md §6): requests are aborted before leaving the browser, recorded, and by
 * default make the test fail. The two local servers stay reachable.
 */
import { FIXTURE_URL } from './support/env';
import { openApp } from './support/navigation';
import { expect, test } from './support/test';

const EXTERNAL_FETCH = 'https://example.com/mestolo-e2e-fetch';
const EXTERNAL_IMAGE = 'https://example.org/mestolo-e2e-image.png';
const EXTERNAL_SOCKET = 'wss://example.net/mestolo-e2e-socket';

test.describe('richieste esterne', () => {
  test.use({ failOnExternalRequest: false });

  test('sono bloccate e registrate, i server locali no', async ({ page, blockedRequests }) => {
    await openApp(page, '/');

    const fetchResult = await page.evaluate(async (url) => {
      try {
        await fetch(url, { mode: 'no-cors' });
        return 'reached';
      } catch {
        return 'blocked';
      }
    }, EXTERNAL_FETCH);
    expect(fetchResult).toBe('blocked');

    const imageResult = await page.evaluate(
      (src) =>
        new Promise<string>((resolve) => {
          const img = document.createElement('img');
          img.onload = () => resolve('loaded');
          img.onerror = () => resolve('blocked');
          img.src = src;
          document.body.append(img);
        }),
      EXTERNAL_IMAGE,
    );
    expect(imageResult).toBe('blocked');

    const socketResult = await page.evaluate(
      (url) =>
        new Promise<string>((resolve) => {
          const socket = new WebSocket(url);
          socket.onopen = () => resolve('open');
          socket.onclose = () => resolve('blocked');
        }),
      EXTERNAL_SOCKET,
    );
    expect(socketResult).toBe('blocked');

    expect(blockedRequests).toEqual(
      expect.arrayContaining([EXTERNAL_FETCH, EXTERNAL_IMAGE, EXTERNAL_SOCKET]),
    );

    // The app server answered (the page loaded) and the fixture server is reachable.
    const before = blockedRequests.length;
    const fixture = await page.goto(`${FIXTURE_URL}/example-recipe.html`);
    expect(fixture?.status()).toBe(200);
    await expect(page.getByTestId('fixture-title')).toBeVisible();
    expect(blockedRequests).toHaveLength(before);
  });
});

test.describe('con le impostazioni predefinite', () => {
  // The fixture fails the test in its teardown when something was blocked: this test
  // is expected to fail, and Playwright reports it as passed only if it does.
  test.fail(true, 'a blocked external request must fail the test');

  test('una richiesta esterna fa fallire il test', async ({ page }) => {
    await openApp(page, '/');
    await page.evaluate(async (url) => {
      await fetch(url, { mode: 'no-cors' }).catch(() => undefined);
    }, EXTERNAL_FETCH);
  });
});
