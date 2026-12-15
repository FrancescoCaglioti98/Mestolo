#!/usr/bin/env node
/**
 * `make lighthouse` (T60, PIANO.md §8): Lighthouse on the **mobile profile** (Lighthouse's
 * default: Android Chrome user agent, phone screen, touch) and Chrome's **installability**
 * check, against the app served from the production build.
 *
 * - The instance: `MESTOLO_LIGHTHOUSE_URL` (e.g. the container of `make ci`), or else a
 *   dedicated server started here (`scripts/e2e_server.py`: production build of the SPA
 *   served by FastAPI, empty temporary database) on `MESTOLO_LIGHTHOUSE_PORT` (default
 *   `MESTOLO_E2E_PORT`, default 8765; it also uses that port + 2, + 3 and + 4, like the E2E).
 * - With the dedicated server every page is audited twice: **empty** (first launch, the
 *   empty states) and **with the demo data** (`POST /api/demo`, T53).
 * - Accessibility must be ≥ 90 on every page; the installability check (the one behind
 *   Chrome's install prompt, `Page.getInstallabilityErrors`, in a normal non-incognito
 *   profile of Playwright's Chromium) must find no error. Lighthouse ≥ 12 has no PWA
 *   category, so installability is not a Lighthouse score any more.
 * - No external network: Chrome resolves only 127.0.0.1/localhost (`--host-resolver-rules`).
 * - Reports: `.cache/lighthouse/<phase>-<page>.report.{html,json}` and `summary.json`.
 *
 * Exit code 0 when every page passes, 1 otherwise.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

import * as chromeLauncher from 'chrome-launcher';
import lighthouse from 'lighthouse';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const OUT = path.join(ROOT, '.cache', 'lighthouse');
/** Playwright (and its Chromium) from the frontend's dependencies. */
const { chromium } = createRequire(path.join(ROOT, 'frontend', 'package.json'))('@playwright/test');

const MIN_ACCESSIBILITY = 0.9;
const CATEGORIES = ['accessibility', 'best-practices', 'seo'];
const PAGES = ['/', '/plan', '/recipes', '/shopping', '/pantry'];
/** Chrome never resolves a host other than the local instance. */
const OFFLINE_FLAGS = ['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost'];

function port(name, fallback) {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  if (!/^\d+$/.test(raw) || Number(raw) <= 0 || Number(raw) > 65535) {
    throw new Error(`${name} must be a TCP port, got "${raw}"`);
  }
  return Number(raw);
}

function localToday() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

async function waitForHealth(base, seconds = 180) {
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    try {
      if ((await fetch(`${base}/api/health`)).ok) return;
    } catch {
      // not up yet
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error(`${base} did not answer /api/health`);
}

/** The dedicated server (production build, empty database), stopped at the end. */
async function startServer(appPort) {
  const env = {
    ...process.env,
    MESTOLO_E2E_PORT: String(appPort),
    MESTOLO_E2E_DATA_DIR: path.join(OUT, 'data'),
  };
  const child = spawn('python3', [path.join(ROOT, 'scripts', 'e2e_server.py')], { env, stdio: 'inherit' });
  const base = `http://127.0.0.1:${appPort}`;
  await waitForHealth(base);
  return { base, stop: () => child.kill('SIGTERM'), child };
}

async function audit(chrome, base, phase, pages = PAGES) {
  const results = [];
  for (const page of pages) {
    const runner = await lighthouse(`${base}${page}`, {
      port: chrome.port,
      output: ['html', 'json'],
      onlyCategories: CATEGORIES,
      logLevel: 'error',
    });
    const name = `${phase}-${page === '/' ? 'home' : page.slice(1).replaceAll('/', '-')}`;
    const [html, json] = runner.report;
    await fs.writeFile(path.join(OUT, `${name}.report.html`), html);
    await fs.writeFile(path.join(OUT, `${name}.report.json`), json);
    const { categories, configSettings, audits } = runner.lhr;
    const scores = Object.fromEntries(CATEGORIES.map((id) => [id, categories[id].score]));
    const failing = categories.accessibility.auditRefs
      .filter((ref) => ref.weight > 0 && audits[ref.id].score !== null && audits[ref.id].score < 1)
      .map((ref) => ref.id);
    results.push({ phase, page, formFactor: configSettings.formFactor, scores, failingAccessibilityAudits: failing });
    console.log(
      `[lighthouse] ${phase.padEnd(8)} ${page.padEnd(10)} ` +
        CATEGORIES.map((id) => `${id} ${Math.round(scores[id] * 100)}`).join(' · ') +
        (failing.length ? `  (a11y da sistemare: ${failing.join(', ')})` : ''),
    );
  }
  return results;
}

/** Chrome's own installability check, in a normal (non-incognito) profile. */
async function installability(base) {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'mestolo-install-'));
  const context = await chromium.launchPersistentContext(profile, { channel: 'chromium', args: OFFLINE_FLAGS });
  try {
    const page = await context.newPage();
    await page.goto(`${base}/`);
    const cdp = await context.newCDPSession(page);
    const manifest = await cdp.send('Page.getAppManifest');
    let errors = [];
    for (let attempt = 0; attempt < 10; attempt += 1) {
      errors = (await cdp.send('Page.getInstallabilityErrors')).installabilityErrors ?? [];
      if (errors.length === 0) break;
      await page.waitForTimeout(500);
    }
    return { manifestUrl: manifest.url, manifestErrors: manifest.errors, installabilityErrors: errors.map((e) => e.errorId) };
  } finally {
    await context.close();
    await fs.rm(profile, { recursive: true, force: true });
  }
}

async function main() {
  await fs.rm(OUT, { recursive: true, force: true });
  await fs.mkdir(OUT, { recursive: true });
  const explicit = process.env.MESTOLO_LIGHTHOUSE_URL?.replace(/\/$/, '');
  const server = explicit ? null : await startServer(port('MESTOLO_LIGHTHOUSE_PORT', port('MESTOLO_E2E_PORT', 8765)));
  const base = explicit ?? server.base;
  const chrome = await chromeLauncher.launch({
    chromePath: chromium.executablePath(),
    chromeFlags: ['--headless=new', ...OFFLINE_FLAGS],
  });
  try {
    const results = await audit(chrome, base, server ? 'vuoto' : 'istanza');
    if (server) {
      const seeded = await fetch(`${base}/api/demo?today=${localToday()}`, { method: 'POST' });
      if (!seeded.ok) throw new Error(`POST /api/demo: HTTP ${seeded.status}`);
      // The pages of the sections, plus a recipe card (photo-less demo recipe).
      const list = await (await fetch(`${base}/api/recipes?today=${localToday()}`)).json();
      const recipe = `/recipes/${list.items[0].id}`;
      results.push(...(await audit(chrome, base, 'con-dati', [...PAGES, recipe])));
    }
    const install = await installability(base);
    console.log(`[lighthouse] installabilità: ${JSON.stringify(install)}`);
    const summary = { base, date: new Date().toISOString(), lighthouse: JSON.parse(await fs.readFile(path.join(HERE, 'node_modules', 'lighthouse', 'package.json'), 'utf8')).version, results, installability: install };
    await fs.writeFile(path.join(OUT, 'summary.json'), JSON.stringify(summary, null, 2));

    const low = results.filter((r) => r.scores.accessibility < MIN_ACCESSIBILITY);
    const ok = low.length === 0 && install.installabilityErrors.length === 0 && install.manifestErrors.length === 0;
    console.log(ok ? '[lighthouse] ok' : `[lighthouse] FALLITO: ${JSON.stringify({ low, install })}`);
    return ok ? 0 : 1;
  } finally {
    chrome.kill();
    server?.stop();
  }
}

process.exitCode = await main();
