/**
 * Client-side navigation helpers (CLAUDE.md, "Test").
 *
 * `page.goto` reloads the page and empties the TanStack Query cache, which hides
 * cache-invalidation bugs (LEZIONI.md §5: after a change the shopping list and the
 * plan showed stale data, found only by a real E2E). Use `openApp` once to enter the app, then move with
 * `navigateByLink`, which clicks a real link of the app and **fails if the click
 * caused a full page load** instead of a client-side route change.
 */
import type { Locator, Page } from '@playwright/test';

import { expect } from '@playwright/test';

/** Property set on `window` by `openApp`: it disappears if the document is reloaded. */
const MARKER = '__mestoloE2eDocument';

async function markDocument(page: Page): Promise<void> {
  await page.evaluate((key) => {
    (window as unknown as Record<string, boolean>)[key] = true;
  }, MARKER);
}

async function documentIsMarked(page: Page): Promise<boolean> {
  return page.evaluate(
    (key) => (window as unknown as Record<string, boolean | undefined>)[key] === true,
    MARKER,
  );
}

function pathMatches(url: URL, expected: string | RegExp): boolean {
  const current = url.pathname + url.search;
  if (typeof expected !== 'string') return expected.test(current);
  return url.pathname === expected || current === expected;
}

/**
 * Enter the app with a real page load (the only allowed `page.goto` in a flow) and
 * mark the document, so later helpers can prove that no reload happened.
 */
export async function openApp(page: Page, path = '/'): Promise<void> {
  await page.goto(path);
  await markDocument(page);
}

/**
 * Click an in-app link and wait for the client-side route change.
 *
 * @param link a Locator, or the accessible name of a link (`getByRole('link', { name })`)
 * @param expectedPath the pathname (`'/recipes'`, or `'/recipes?q=x'` with the query)
 *   or a RegExp tested against pathname + search
 */
export async function navigateByLink(
  page: Page,
  link: Locator | string | RegExp,
  expectedPath: string | RegExp,
): Promise<void> {
  if (!(await documentIsMarked(page))) {
    throw new Error('navigateByLink: call openApp(page, path) first');
  }
  const locator =
    typeof link === 'string' || link instanceof RegExp
      ? page.getByRole('link', { name: link, exact: typeof link === 'string' })
      : link;
  await locator.click();
  await expect(page).toHaveURL((url) => pathMatches(url, expectedPath));
  expect(
    await documentIsMarked(page),
    'the link caused a full page load: client-side navigation is required',
  ).toBe(true);
}

/** Assert that the document loaded by `openApp` is still the current one (no reload so far). */
export async function expectNoReload(page: Page): Promise<void> {
  expect(await documentIsMarked(page), 'the page was reloaded since openApp()').toBe(true);
}
