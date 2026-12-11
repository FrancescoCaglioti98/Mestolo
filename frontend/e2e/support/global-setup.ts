import fs from 'node:fs/promises';
import path from 'node:path';

import { DATA_REGISTRY, registryProblems } from './data-registry';
import { E2E_DIR, SCREENSHOT_DIR } from './env';

/** Every `*.spec.ts` under `e2e/`, as paths relative to it with `/` separators. */
async function specFiles(): Promise<string[]> {
  const entries = await fs.readdir(E2E_DIR, { recursive: true });
  return entries
    .filter((entry) => entry.endsWith('.spec.ts'))
    .map((entry) => entry.split(path.sep).join('/'))
    .sort();
}

/**
 * Before the run: refuse to start if the data registry is inconsistent (a spec not
 * registered, two specs sharing a week or a name), then empty the screenshot folder
 * so no stale image survives.
 */
export default async function globalSetup(): Promise<void> {
  const problems = registryProblems(DATA_REGISTRY, await specFiles());
  if (problems.length > 0) {
    throw new Error(`e2e/support/data-registry.ts:\n- ${problems.join('\n- ')}`);
  }
  await fs.rm(SCREENSHOT_DIR, { recursive: true, force: true });
}
