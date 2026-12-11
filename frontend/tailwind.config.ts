import type { Config } from 'tailwindcss';

/**
 * Tailwind configuration. The design tokens (colours, radii, shadows, light/dark
 * theme) arrive with the design system (T04, docs/design.md).
 */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'media',
  theme: { extend: {} },
  plugins: [],
} satisfies Config;
