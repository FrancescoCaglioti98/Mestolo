// @vitest-environment node
/// <reference types="node" />
import { readFileSync } from 'node:fs';

import { describe, expect, it } from 'vitest';

const css = readFileSync(new URL('../index.css', import.meta.url), 'utf8');

/**
 * WCAG AA contrast (PIANO §5) of the text/background token pairs in index.css,
 * in both themes. Changing a colour token must keep these pairs ≥ 4.5:1.
 */
type Tokens = Record<string, string>;

function parseTokens(block: string): Tokens {
  const tokens: Tokens = {};
  for (const match of block.matchAll(/--([\w-]+):\s*([^;]+);/g)) tokens[match[1]!] = match[2]!.trim();
  return tokens;
}

function blockAfter(marker: string): string {
  const start = css.indexOf(marker);
  if (start < 0) throw new Error(`missing ${marker} in index.css`);
  const open = css.indexOf('{', css.indexOf(':root', start));
  return css.slice(open, css.indexOf('}', open));
}

const light = parseTokens(blockAfter('@layer base'));
const dark = { ...light, ...parseTokens(blockAfter('@media (prefers-color-scheme: dark)')) };

function hslToRgb(value: string): [number, number, number] {
  const [h, s, l] = value.split(/\s+/).map((part) => parseFloat(part)) as [number, number, number];
  const sat = s / 100;
  const lig = l / 100;
  const k = (n: number) => (n + h / 30) % 12;
  const a = sat * Math.min(lig, 1 - lig);
  const f = (n: number) => lig - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [f(0), f(8), f(4)];
}

function luminance(value: string): number {
  const [r, g, b] = hslToRgb(value).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)) as [
    number,
    number,
    number,
  ];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** [text, background] pairs used by the components. */
const PAIRS: [string, string][] = [
  ['foreground', 'background'],
  ['foreground', 'surface'],
  ['foreground', 'muted'],
  ['muted-foreground', 'background'],
  ['muted-foreground', 'surface'],
  ['muted-foreground', 'muted'],
  ['primary-foreground', 'primary'],
  ['primary', 'surface'],
  ['primary', 'background'],
  ['accent-foreground', 'accent'],
  ['success', 'success-soft'],
  ['warning', 'warning-soft'],
  ['danger', 'danger-soft'],
  ['danger', 'surface'],
  ['info', 'info-soft'],
  ['danger-solid-foreground', 'danger-solid'],
];

describe('colour tokens', () => {
  it('parse both themes', () => {
    expect(Object.keys(light)).toContain('primary');
    expect(dark.background).not.toBe(light.background);
  });

  for (const [name, tokens] of [
    ['light', light],
    ['dark', dark],
  ] as const) {
    it.each(PAIRS)(`${name}: %s on %s is at least 4.5:1`, (text, background) => {
      expect(tokens[text], text).toBeDefined();
      expect(tokens[background], background).toBeDefined();
      expect(contrast(tokens[text]!, tokens[background]!)).toBeGreaterThanOrEqual(4.5);
    });
  }

  it('the contrast helper matches known values', () => {
    expect(contrast('0 0% 0%', '0 0% 100%')).toBeCloseTo(21, 1);
    expect(contrast('0 0% 100%', '0 0% 100%')).toBeCloseTo(1, 5);
  });
});
