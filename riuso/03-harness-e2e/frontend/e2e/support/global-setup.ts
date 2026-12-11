import fs from 'node:fs/promises';

import { SCREENSHOT_DIR } from './env';

/** Start every run with an empty screenshot folder, so no stale image survives. */
export default async function globalSetup(): Promise<void> {
  await fs.rm(SCREENSHOT_DIR, { recursive: true, force: true });
}
