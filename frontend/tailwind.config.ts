import type { Config } from 'tailwindcss';

/**
 * Design tokens (T04, docs/design.md). Colours are CSS variables defined in
 * `src/index.css` as HSL triplets, so light/dark switch in one place (the
 * `prefers-color-scheme` media query) and every utility (`bg-primary`,
 * `text-muted-foreground`, `border-border/60`, …) follows the theme.
 */
function token(name: string): string {
  return `hsl(var(--${name}) / <alpha-value>)`;
}

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'media',
  theme: {
    extend: {
      colors: {
        background: token('background'),
        foreground: token('foreground'),
        surface: token('surface'),
        muted: { DEFAULT: token('muted'), foreground: token('muted-foreground') },
        border: token('border'),
        ring: token('ring'),
        overlay: token('overlay'),
        primary: { DEFAULT: token('primary'), foreground: token('primary-foreground') },
        accent: { DEFAULT: token('accent'), foreground: token('accent-foreground') },
        success: { DEFAULT: token('success'), soft: token('success-soft') },
        warning: { DEFAULT: token('warning'), soft: token('warning-soft') },
        danger: {
          DEFAULT: token('danger'),
          soft: token('danger-soft'),
          solid: token('danger-solid'),
          'solid-foreground': token('danger-solid-foreground'),
        },
        info: { DEFAULT: token('info'), soft: token('info-soft') },
      },
      fontFamily: {
        // Inter only if installed locally: nothing is downloaded (E2E block external hosts).
        sans: [
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          '"Segoe UI"',
          'Roboto',
          '"Helvetica Neue"',
          'Arial',
          'sans-serif',
        ],
      },
      borderRadius: {
        lg: 'calc(var(--radius) - 0.25rem)',
        xl: 'var(--radius)',
        '2xl': 'calc(var(--radius) + 0.25rem)',
        '3xl': 'calc(var(--radius) + 0.75rem)',
      },
      boxShadow: {
        card: '0 1px 2px hsl(var(--shadow) / 0.06), 0 4px 16px hsl(var(--shadow) / 0.06)',
        raised: '0 8px 32px hsl(var(--shadow) / 0.18)',
      },
      spacing: {
        // Height of the mobile bottom navigation (without the safe area).
        'bottom-nav': '4.25rem',
      },
      minHeight: { touch: '2.75rem' },
      minWidth: { touch: '2.75rem' },
      keyframes: {
        'fade-in': { from: { opacity: '0' }, to: { opacity: '1' } },
        'slide-up': { from: { transform: 'translateY(100%)' }, to: { transform: 'translateY(0)' } },
        'slide-in-right': {
          from: { transform: 'translateX(100%)' },
          to: { transform: 'translateX(0)' },
        },
        'scale-in': {
          from: { opacity: '0', transform: 'scale(0.96)' },
          to: { opacity: '1', transform: 'scale(1)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 150ms ease-out',
        'slide-up': 'slide-up 200ms cubic-bezier(0.32, 0.72, 0, 1)',
        'slide-in-right': 'slide-in-right 200ms cubic-bezier(0.32, 0.72, 0, 1)',
        'scale-in': 'scale-in 150ms ease-out',
      },
    },
  },
  plugins: [],
} satisfies Config;
